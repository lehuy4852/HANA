"""Salon account, batch 3 (owner 2026-12-08): the "Chăm sóc khách hàng" section and the salon's own Google Drive.

1. Zalo of the salon. The salon sees, for each Zalo nick Hana's owner handed it (salon_care.salon_nicks), the assistant
   on duty there and changes two things itself: who the assistant answers ("chon" = only chosen people, "nhom" = every
   private chat; "all", which also answers groups, stays with Hana's owner) and auto-accepting friend requests.
2. The assistant reads customer data. When the salon switches it on, every customer whose phone number has a Zalo
   account gets one document `rieng-theo-nhom/<zalo uid>/ho-so-khach-<slug>.md` in the brain of the assistant on duty.
   A file in that folder is only ever read in the chat with that uid (chatbot_grounding.SCOPED_DIR), so a customer's
   assistant sees that customer's visits and nobody else's. Phone -> uid goes through zalo_phone_lookup (cached, and
   capped per hour server-wide), so a big imported list fills in over several hours. Switching it off deletes the files.
3. Auto-send care. Off until the salon switches it on. At the time slots the salon picks (default 09:30, 15:00, 19:30)
   Hana sends at most N of today's care messages (salon_care.care_list) of the kinds the salon ticked, one by one with a
   pause of 40-90 s, from the salon's nick to the customer's private Zalo. Never a blast: a personal Zalo that writes
   to many people at once gets locked. A number with no Zalo is set aside and stays on the manual list.
4. Care results: what was sent (by hand or automatically), per kind, and whether the customer booked again afterwards.
5. Google Drive of the salon. Hana's owner creates ONE Google OAuth client (scope drive.file, which only reaches files
   the salon itself picks in the Google Picker) and enters it once. Each salon then signs in with its own Google
   account; its token is stored in STATE_DIR/salon/drive/<slug>.json and is never shown to Hana's owner. Picked photos
   are read from Drive at posting time and handed straight to Facebook: nothing is uploaded to Drive and nothing from
   Drive is kept on this server.
"""
from __future__ import annotations

import asyncio
import json
import random
import re
import secrets
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote, urlencode

import httpx
from fastapi import Query, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response

import salon_booking as sb
import salon_care as sc

# ---------------------------------------------------------------- 1. Zalo assistant of the salon's nick
MODES = {"chon": "Chỉ trả lời người được chọn", "nhom": "Trả lời mọi khách nhắn riêng",
         "all": "Trả lời mọi khách và cả nhóm (anh Huy cài)"}
INTAKE_WHY = {"": "Đang tự nhận lời mời kết bạn mỗi giờ", "off": "Đang tắt",
              "chosen_only": "Chưa chạy: trợ lý đang chỉ trả lời người được chọn, bấm \"Trả lời mọi khách\" trước",
              "high_level": "Chưa chạy: trợ lý đang ở mức quyền cao, nhắn anh Huy hạ xuống",
              "off_hours": "Đang ngoài giờ trực của trợ lý", "no_bot": "Nick này chưa có trợ lý"}


def nick_bot(conn_id: str) -> Optional[dict]:
    """The assistant on duty on one Zalo nick (its stored settings), None when there is none. Replaced in tests."""
    try:
        import zalo_personal_channel as zc
        tb = zc._BOTS.get(str(conn_id))
        fn = getattr(tb, "cfg_fn", None)
        return (fn() or None) if callable(fn) else None
    except Exception:  # noqa: BLE001
        return None


def bot_update(bot_id: str, patch: dict) -> Tuple[bool, str]:
    """Change the assistant's settings through the same gate as the owner's form. Replaced in tests."""
    import chatbot_store
    ok, err = chatbot_store.update_bot(bot_id, patch)
    try:
        import zalo_personal_channel as zc
        zc.wake()
    except Exception:  # noqa: BLE001
        pass
    return ok, err


def intake_why(conn_id: str) -> str:
    try:
        import zalo_friend_intake
        return zalo_friend_intake.why_not(conn_id)
    except Exception:  # noqa: BLE001
        return "no_bot"


def _on(v: Any) -> bool:
    return v is True or str(v).strip().lower() in ("1", "true", "on", "bat", "yes")


def assistant_view(d: dict) -> List[dict]:
    out = []
    for n in sc.salon_nicks(d):
        b = nick_bot(n["id"])
        row: Dict[str, Any] = {"conn_id": n["id"], "ten_nick": n["ten"], "co_tro_ly": bool(b)}
        if b:
            mode = b.get("audience") if b.get("audience") in MODES else "nhom"
            why = intake_why(n["id"])
            row.update({"bot_id": b.get("id") or "", "ten_tro_ly": b.get("name") or "Trợ lý Zalo", "che_do": mode,
                        "ten_che_do": MODES[mode], "so_nguoi_chon": len(b.get("people") or []),
                        "nhan_ket_ban": _on(b.get("nhan_ket_ban")), "ket_ban": INTAKE_WHY.get(why, why)})
        out.append(row)
    return out


# ---------------------------------------------------------------- 2. the assistant reads customer data
SCOPED_DIR = "rieng-theo-nhom"
LIVE_LOOKUPS_PER_SYNC = 6          # Zalo caps phone lookups; the inbox search shares the same hourly budget
SYNC_EVERY_S = 3600
MAX_SYNC_CUSTOMERS = 3000


def brain_root(name: str) -> Path:
    import chatbot_runtime
    return Path(chatbot_runtime._deps["brain_root"](name or "brain"))


async def find_uid(conn_id: str, phone: str, live: bool) -> Tuple[str, str, bool]:
    """The Zalo uid of a phone number on one nick: (uid, status, asked_zalo). status: ok, khong_zalo (no account),
    chua_tra (not looked up yet, `live` False), loi. Replaced in tests."""
    import conversations
    import zalo_phone_lookup as zl
    p = conversations.chuan_hoa_sdt(phone)
    if not p:
        return "", "khong_zalo", False
    now = time.time()
    c = zl._cached(str(conn_id), p, now)
    if c is not None:
        return c.get("uid") or "", ("ok" if c.get("uid") else "loi" if c.get("error") else "khong_zalo"), False
    if not live:
        return "", "chua_tra", False
    import zalo_personal_channel as zc
    conn = next((x for x in zc._ket_noi() if str(x.get("id")) == str(conn_id)), None)
    if conn is None:
        return "", "loi", False
    r = await zl._one(conn, p, now)
    return r.get("uid") or "", ("ok" if r.get("uid") else "loi" if r.get("error") else "khong_zalo"), not r.get("cached")


def _dmy(day: str) -> str:
    try:
        return date.fromisoformat(day).strftime("%d/%m/%Y")
    except (TypeError, ValueError):
        return day or ""


def customer_doc(d: dict, c: dict) -> str:
    """The document the assistant reads in the chat with this customer. No staff note: those are internal."""
    salon = d.get("ten") or "Salon"
    lines = [f"# Hồ sơ khách tại {salon}", "",
             "Tài liệu riêng của cuộc chat này: đây là thông tin của chính người đang nhắn. Dùng để hỏi thăm, tư vấn "
             "chăm tóc đúng dịch vụ khách đã làm. Không nhắc số điện thoại, không kể lịch sử cho người khác.", "",
             f"- Tên: {c.get('ten') or 'chưa rõ'}", f"- Số điện thoại: {c.get('sdt') or ''}",
             f"- Số lần đã làm tại salon: {c.get('lan_den') or 0}"]
    if c.get("lan_cuoi"):
        lines.append(f"- Lần gần nhất: {_dmy(c['lan_cuoi'])} ({c.get('so_ngay')} ngày trước)")
    if c.get("dich_vu_hay"):
        lines.append(f"- Hay làm: {c['dich_vu_hay']}")
    if c.get("tho_hay"):
        lines.append(f"- Thợ quen: {c['tho_hay']}")
    if c.get("sinh_nhat"):
        lines.append(f"- Sinh nhật: {c['sinh_nhat']}")
    if c.get("hen_toi"):
        day, _, hour = c["hen_toi"].partition(" ")
        lines.append(f"- Lịch hẹn sắp tới: {hour} ngày {_dmy(day)}")
    rows = sc.history(d, c["key"])[:10]
    status = {"da_den": "đã làm", "xong": "đã làm", "moi": "đã hẹn", "khong_den": "không đến", "huy": "đã huỷ"}
    if rows:
        lines += ["", "## Các lần đặt lịch gần đây"]
        for r in rows:
            who = f", thợ {r['tho']}" if r.get("tho") else ""
            lines.append(f"- {_dmy(r.get('ngay'))} {r.get('gio') or ''}: {r.get('dich_vu') or ''}{who} "
                         f"({status.get(r.get('trang_thai'), r.get('trang_thai') or '')})")
    return "\n".join(lines) + "\n"


def _doc_name(slug: str) -> str:
    return f"ho-so-khach-{slug}.md"


def _remove_docs(root: Path, name: str, keep: Optional[set] = None) -> int:
    n = 0
    base = root / SCOPED_DIR
    if not base.is_dir():
        return 0
    for f in base.glob(f"*/{name}"):
        if keep is not None and f.parent.name in keep:
            continue
        try:
            f.unlink()
            n += 1
            if not any(f.parent.iterdir()):
                f.parent.rmdir()
        except OSError:
            pass
    return n


_SYNCING: Dict[str, float] = {}


async def sync_docs(slug: str, live: int = LIVE_LOOKUPS_PER_SYNC) -> dict:
    """Write (or, when switched off, delete) the per-customer documents for the assistant(s) on the salon's nicks."""
    d = sb._load(slug)
    if d is None:
        return {}
    name = _doc_name(slug)
    roots: Dict[str, Path] = {}
    for n in sc.salon_nicks(d):
        b = nick_bot(n["id"])
        if b:
            roots[n["id"]] = brain_root(b.get("brain") or "brain")
    stat = {"luc": int(time.time()), "khach": 0, "co_zalo": 0, "chua_tra": 0, "khong_zalo": 0, "tro_ly": len(roots)}
    if not d.get("tro_ly_doc_khach"):
        for root in set(roots.values()):
            _remove_docs(root, name)
        return stat
    cs = [c for c in sc.customers(d) if c.get("sdt")]
    cs.sort(key=lambda c: 0 if c.get("hen_toi") else 1)       # stable: upcoming bookings first, then latest visit
    cs = cs[:MAX_SYNC_CUSTOMERS]
    stat["khach"] = len(cs)
    budget = live
    keep: Dict[Path, set] = {}
    for conn, root in roots.items():
        mine = keep.setdefault(root, set())
        for c in cs:
            uid, st, asked = await find_uid(conn, c["sdt"], budget > 0)
            budget -= int(asked)
            if not re.match(r"^\d{3,30}$", uid or ""):
                stat["khong_zalo" if st == "khong_zalo" else "chua_tra"] += 1
                continue
            stat["co_zalo"] += 1
            mine.add(uid)
            f = root / SCOPED_DIR / uid / name
            text = customer_doc(d, c)
            try:
                if not f.is_file() or f.read_text(encoding="utf-8") != text:
                    f.parent.mkdir(parents=True, exist_ok=True)
                    f.write_text(text, encoding="utf-8")
            except OSError:
                continue
    for root, uids in keep.items():
        _remove_docs(root, name, keep=uids)            # a customer removed from the book loses the file too
    with sb._LOCK:
        d = sb._load(slug)
        if d is not None:
            d["tro_ly_dong_bo"] = stat
            sb._save(slug, d)
    return stat


# ---------------------------------------------------------------- 3. auto-send care messages
AUTO_DEFAULT = {"bat": False, "conn_id": "", "khung": ["09:30", "15:00", "19:30"], "moi_khung": 10,
                "loai": ["hoi_tham"]}
SLOT_WINDOW_S = 30 * 60            # a slot still runs if the server was busy up to 30 minutes after its time
GAP_S = (40, 90)                   # pause between two messages of one slot
MAX_PER_SLOT = 30
AUTO_ACTOR = "Trợ lý Zalo (tự gửi)"
_RUNNING: Dict[str, "asyncio.Task"] = {}


def auto_settings(d: dict) -> dict:
    x = d.get("tu_gui") if isinstance(d.get("tu_gui"), dict) else {}
    return {**AUTO_DEFAULT, **{k: x[k] for k in AUTO_DEFAULT if k in x}}


def save_auto_settings(d: dict, body: dict) -> str:
    cur = auto_settings(d)
    nicks = {n["id"] for n in sc.salon_nicks(d)}
    if "conn_id" in body:
        cid = str(body.get("conn_id") or "")
        if cid and cid not in nicks:
            return "Chọn một nick Zalo đã được giao cho salon."
        cur["conn_id"] = cid
    if "khung" in body:
        slots = sorted({s for s in (body.get("khung") or []) if isinstance(s, str) and re.match(r"^([01]\d|2[0-3]):[0-5]\d$", s)})
        if not slots:
            return "Chọn ít nhất một khung giờ gửi."
        if any(not "07:00" <= s <= "21:30" for s in slots):
            return "Khung giờ gửi nên từ 07:00 đến 21:30 để không làm phiền khách."
        cur["khung"] = slots[:6]
    if "moi_khung" in body:
        try:
            n = int(body.get("moi_khung"))
        except (TypeError, ValueError):
            return "Số tin mỗi khung phải là số."
        if not 1 <= n <= MAX_PER_SLOT:
            return f"Mỗi khung gửi từ 1 đến {MAX_PER_SLOT} tin."
        cur["moi_khung"] = n
    if "loai" in body:
        cur["loai"] = [k for k in sc.CARE_KINDS if k in (body.get("loai") or [])]
    if "bat" in body:
        cur["bat"] = body.get("bat") is True
    if cur["bat"]:
        if not cur["conn_id"] and len(nicks) == 1:
            cur["conn_id"] = next(iter(nicks))
        if cur["conn_id"] not in nicks:
            return "Chọn nick Zalo dùng để gửi trước khi bật."
        if not cur["loai"]:
            return "Tích ít nhất một loại tin để tự gửi."
    d["tu_gui"] = cur
    return ""


async def zalo_dm(conn_id: str, uid: str, text: str) -> Tuple[bool, str]:
    """Send one text to a customer's PRIVATE Zalo chat from the salon's nick. Replaced in tests."""
    import zalo_cli
    conn, why = zalo_cli.pick_connection(zalo_cli.connections(), conn_id)
    if conn is None:
        return False, "Nick Zalo không còn bật: " + why
    ok, _data, err = await zalo_cli.run_cli(conn, ["msg", "send"], [uid, text], timeout=40)
    return ok, ("" if ok else (err or "Zalo không gửi được"))[:300]


def _log(d: dict, row: dict) -> None:
    d["tu_gui_nhat_ky"] = ([row] + list(d.get("tu_gui_nhat_ky") or []))[:300]


def _skipped(d: dict) -> Dict[str, dict]:
    x = d.get("tu_gui_loi") if isinstance(d.get("tu_gui_loi"), dict) else {}
    cutoff = time.time() - 30 * 86400
    return {k: v for k, v in x.items() if isinstance(v, dict) and float(v.get("luc") or 0) >= cutoff}


async def run_slot(slug: str, gap: Tuple[float, float] = GAP_S) -> int:
    """Send one slot's worth of care messages. Returns how many were sent."""
    d = sb._load(slug)
    if d is None:
        return 0
    cfg = auto_settings(d)
    conn = cfg["conn_id"]
    skipped = _skipped(d)
    items = [x for x in sc.care_list(d)[0] if x["loai"] in cfg["loai"] and x["id"] not in skipped]
    sent = 0
    for x in items:
        if sent >= cfg["moi_khung"]:
            break
        uid, st, _asked = await find_uid(conn, x["sdt"], True)
        if not uid:
            if st == "khong_zalo":
                with sb._LOCK:
                    d = sb._load(slug)
                    d["tu_gui_loi"] = {**_skipped(d), x["id"]: {"ly_do": "Số này chưa có Zalo", "luc": int(time.time())}}
                    _log(d, {"luc": int(time.time()), "ten": x.get("ten"), "loai": x["loai"], "ok": False,
                             "loi": "Số này chưa có Zalo"})
                    sb._save(slug, d)
            continue                                    # a lookup error: try again at the next slot
        if sent:
            await asyncio.sleep(random.uniform(*gap))
        ok, err = await zalo_dm(conn, uid, x["tin"])
        with sb._LOCK:
            d = sb._load(slug)
            if ok:
                sc.mark_care(d, x["id"], "gui", AUTO_ACTOR, {**x, "kenh": "zalo_tu_dong"})
            else:
                d["tu_gui_loi"] = {**_skipped(d), x["id"]: {"ly_do": err, "luc": int(time.time())}}
            _log(d, {"luc": int(time.time()), "ten": x.get("ten"), "loai": x["loai"], "ok": ok, "loi": err})
            sb._save(slug, d)
        sent += int(ok)
        if not ok and "không còn bật" in err:
            break
    return sent


def due_slot(cfg: dict, done: List[str], now: datetime) -> str:
    """The slot to run now ("" for none): its time has come within SLOT_WINDOW_S and it did not run today."""
    for s in cfg.get("khung") or []:
        h, m = (int(v) for v in s.split(":"))
        at = now.replace(hour=h, minute=m, second=0, microsecond=0)
        if at <= now < at + timedelta(seconds=SLOT_WINDOW_S) and s not in done:
            return s
    return ""


async def tick(now: Optional[datetime] = None) -> None:
    """One pass of the background loop over every salon."""
    now = now or datetime.now(sb.TZ)
    today = now.date().isoformat()
    for slug in sb._slugs():
        d = sb._load(slug)
        if d is None:
            continue
        if d.get("tro_ly_doc_khach") and time.time() - _SYNCING.get(slug, 0) > SYNC_EVERY_S:
            _SYNCING[slug] = time.time()
            asyncio.get_running_loop().create_task(sync_docs(slug))
        cfg = auto_settings(d)
        if not cfg["bat"] or (slug in _RUNNING and not _RUNNING[slug].done()):
            continue
        ran = d.get("tu_gui_da_chay") if isinstance(d.get("tu_gui_da_chay"), dict) else {}
        slot = due_slot(cfg, ran.get(today) or [], now)
        if not slot:
            continue
        with sb._LOCK:
            d = sb._load(slug)
            d["tu_gui_da_chay"] = {today: list((d.get("tu_gui_da_chay") or {}).get(today) or []) + [slot]}
            sb._save(slug, d)
        _RUNNING[slug] = asyncio.get_running_loop().create_task(run_slot(slug))


async def _loop() -> None:
    await asyncio.sleep(30)
    while True:
        try:
            await tick()
        except Exception as e:  # noqa: BLE001 - the loop must survive one broken salon
            print(f"[salon] care loop: {type(e).__name__}: {e}")
        await asyncio.sleep(60)


# ---------------------------------------------------------------- 4. care results
def care_results(d: dict, start: str, end: str) -> dict:
    a = datetime.combine(date.fromisoformat(start), datetime.min.time(), tzinfo=sb.TZ).timestamp()
    z = datetime.combine(date.fromisoformat(end), datetime.min.time(), tzinfo=sb.TZ).timestamp() + 86400
    by_key: Dict[str, List[dict]] = {}
    for b in d.get("lich") or []:
        k = sc._key(b)
        if k and b.get("trang_thai") != "huy":
            by_key.setdefault(k, []).append(b)
    booking = {str(b.get("id")): b for b in d.get("lich") or []}
    names = {k: v["ten"] for k, v in sc.CARE_DEFAULT.items()}
    kinds = {k: {"loai": k, "ten": names[k], "gui": 0, "dat_lai": 0} for k in sc.CARE_KINDS}
    rows, skipped, auto, manual = [], 0, 0, 0
    for iid, v in (d.get("cham_gui") or {}).items():
        if not isinstance(v, dict) or not a <= float(v.get("luc") or 0) < z:
            continue
        if v.get("kieu") == "bo_qua":
            skipped += 1
            continue
        kind = v.get("loai") or iid.split(":")[0]
        if kind not in kinds:
            continue
        key, name = v.get("key") or "", v.get("ten") or ""
        if not key:                                     # marked before 2026-12-08: the id still names the customer
            ref = iid.split(":")[1] if ":" in iid else ""
            b = booking.get(ref)
            key = sc._key(b) if b else (ref if kind in ("quay_lai", "sinh_nhat") else "")
            name = (b or {}).get("ten") or next((x.get("ten") for x in by_key.get(key, []) if x.get("ten")), "")
        again = sorted((b for b in by_key.get(key, []) if float(b.get("tao_luc") or 0) > float(v["luc"])),
                       key=lambda b: b.get("tao_luc") or 0)
        kinds[kind]["gui"] += 1
        kinds[kind]["dat_lai"] += int(bool(again))
        is_auto = v.get("kenh") == "zalo_tu_dong"
        auto += int(is_auto)
        manual += int(not is_auto)
        rows.append({"luc": int(v["luc"]), "ten": name, "loai": kind, "ten_loai": names[kind],
                     "boi": v.get("boi") or "", "tu_dong": is_auto,
                     "dat_lai": f"{again[0].get('ngay')} {again[0].get('dich_vu') or ''}".strip() if again else ""})
    rows.sort(key=lambda r: -r["luc"])
    fails = [x for x in d.get("tu_gui_nhat_ky") or [] if not x.get("ok") and a <= float(x.get("luc") or 0) < z]
    return {"tu": start, "den": end, "gui": auto + manual, "tu_dong": auto, "tay": manual, "bo_qua": skipped,
            "dat_lai": sum(k["dat_lai"] for k in kinds.values()), "theo_loai": list(kinds.values()),
            "ds": rows[:300], "loi": fails[:50]}


# ---------------------------------------------------------------- 5. the salon's own Google Drive
GOOGLE_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"
GOOGLE_REVOKE = "https://oauth2.googleapis.com/revoke"
GOOGLE_USER = "https://openidconnect.googleapis.com/v1/userinfo"
DRIVE = "https://www.googleapis.com/drive/v3"
SCOPES = "https://www.googleapis.com/auth/drive.file openid email"
CALLBACK = "/salon/drive/goi-lai"
MAX_DRIVE_PHOTO = 15 << 20
_STATES: Dict[str, Tuple[str, float]] = {}
_ACCESS: Dict[str, Tuple[str, float]] = {}


def _gdir() -> Path:
    return sb._dir() / "drive"


def _read(p: Path) -> dict:
    try:
        x = json.loads(p.read_text(encoding="utf-8"))
        return x if isinstance(x, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(p: Path, data: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    try:
        tmp.chmod(0o600)
    except OSError:
        pass
    tmp.replace(p)


def app_cfg() -> dict:
    return _read(_gdir() / "_app.json")


def _salon_token(slug: str) -> dict:
    return _read(_gdir() / f"{slug}.json")


def public_base(request: Request) -> str:
    h = request.headers
    proto = (h.get("x-forwarded-proto") or request.url.scheme or "https").split(",")[0].strip()
    host = (h.get("x-forwarded-host") or h.get("host") or request.url.netloc).split(",")[0].strip()
    return f"{proto}://{host}"


def drive_status(slug: str, owner: bool, request: Request) -> dict:
    cfg = app_cfg()
    tok = _salon_token(slug)
    out = {"cau_hinh": bool(cfg.get("client_id") and cfg.get("client_secret")), "da_noi": bool(tok.get("refresh_token")),
           "email": tok.get("email") or "", "noi_luc": tok.get("luc") or 0, "chu": owner}
    if owner:
        out.update({"client_id": cfg.get("client_id") or "", "co_secret": bool(cfg.get("client_secret")),
                    "api_key": cfg.get("api_key") or "", "app_id": cfg.get("app_id") or "",
                    "redirect": cfg.get("redirect") or public_base(request) + CALLBACK,
                    "goc_web": public_base(request)})
    return out


def save_app_cfg(body: dict, request: Request) -> str:
    cur = app_cfg()
    cid = str(body.get("client_id") or "").strip()
    if not re.match(r"^[\w.-]{10,200}\.apps\.googleusercontent\.com$", cid):
        return "Mã ứng dụng (Client ID) phải có đuôi .apps.googleusercontent.com."
    secret = str(body.get("client_secret") or "").strip() or cur.get("client_secret") or ""
    if not re.match(r"^[\w-]{10,100}$", secret):
        return "Thiếu mật mã ứng dụng (Client secret)."
    key = str(body.get("api_key") or "").strip()
    if not re.match(r"^[\w-]{20,80}$", key):
        return "Thiếu khoá API (API key) cho khung chọn ảnh Google."
    app_id = re.sub(r"\D", "", str(body.get("app_id") or ""))[:20]
    if not app_id:
        return "Thiếu số dự án (Project number)."
    _write(_gdir() / "_app.json", {"client_id": cid, "client_secret": secret, "api_key": key, "app_id": app_id,
                                    "redirect": public_base(request) + CALLBACK, "luc": int(time.time())})
    return ""


async def google_post(url: str, data: dict) -> dict:
    """POST a form to Google, JSON back. Replaced in tests."""
    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.post(url, data=data)
    try:
        j = r.json()
    except ValueError:
        j = {}
    if r.status_code >= 400:
        raise RuntimeError(str(j.get("error_description") or j.get("error") or f"lỗi {r.status_code}")[:200])
    return j


async def google_get(url: str, token: str, params: Optional[dict] = None) -> Tuple[int, bytes, str]:
    """GET with a bearer token: (status, body, content type). Replaced in tests."""
    async with httpx.AsyncClient(timeout=60, follow_redirects=True) as client:
        r = await client.get(url, params=params, headers={"Authorization": f"Bearer {token}"})
    return r.status_code, r.content, r.headers.get("content-type", "")


def auth_url(slug: str) -> Tuple[str, str]:
    cfg = app_cfg()
    if not cfg.get("client_id"):
        return "", "Anh Huy chưa cài ứng dụng Google cho Hana."
    now = time.time()
    for k in [k for k, (_s, exp) in _STATES.items() if exp < now]:
        _STATES.pop(k, None)
    state = secrets.token_urlsafe(24)
    _STATES[state] = (slug, now + 600)
    q = {"client_id": cfg["client_id"], "redirect_uri": cfg["redirect"], "response_type": "code", "scope": SCOPES,
         "access_type": "offline", "prompt": "consent select_account", "include_granted_scopes": "true", "state": state}
    return f"{GOOGLE_AUTH}?{urlencode(q)}", ""


async def finish_auth(code: str, state: str) -> Tuple[str, str]:
    """(slug, error) after Google sent the salon back with a code."""
    slug, exp = _STATES.pop(state or "", ("", 0.0))
    if not slug or exp < time.time():
        return "", "Phiên kết nối đã hết hạn, bấm Kết nối Google Drive lại."
    cfg = app_cfg()
    try:
        tok = await google_post(GOOGLE_TOKEN, {"code": code, "client_id": cfg.get("client_id"),
                                               "client_secret": cfg.get("client_secret"),
                                               "redirect_uri": cfg.get("redirect"), "grant_type": "authorization_code"})
    except Exception as e:  # noqa: BLE001
        return slug, f"Google từ chối: {e}"
    if not tok.get("refresh_token"):
        return slug, "Google không trả mã lâu dài. Vào myaccount.google.com/permissions gỡ quyền của ứng dụng rồi kết nối lại."
    email = ""
    try:
        st, body, _ct = await google_get(GOOGLE_USER, tok.get("access_token") or "")
        if st == 200:
            email = str(json.loads(body).get("email") or "")[:120]
    except Exception:  # noqa: BLE001
        pass
    _write(_gdir() / f"{slug}.json", {"refresh_token": tok["refresh_token"], "email": email, "luc": int(time.time())})
    _ACCESS[slug] = (tok.get("access_token") or "", time.time() + int(tok.get("expires_in") or 3000) - 120)
    return slug, ""


async def access_token(slug: str) -> Tuple[str, str]:
    tok, exp = _ACCESS.get(slug, ("", 0.0))
    if tok and exp > time.time():
        return tok, ""
    saved = _salon_token(slug)
    if not saved.get("refresh_token"):
        return "", "Salon chưa kết nối Google Drive."
    cfg = app_cfg()
    try:
        j = await google_post(GOOGLE_TOKEN, {"refresh_token": saved["refresh_token"], "client_id": cfg.get("client_id"),
                                             "client_secret": cfg.get("client_secret"), "grant_type": "refresh_token"})
    except Exception as e:  # noqa: BLE001
        return "", f"Kết nối Google Drive đã hết hiệu lực ({e}). Bấm Kết nối lại."
    _ACCESS[slug] = (j.get("access_token") or "", time.time() + int(j.get("expires_in") or 3000) - 120)
    return _ACCESS[slug][0], ""


async def disconnect(slug: str) -> None:
    saved = _salon_token(slug)
    _ACCESS.pop(slug, None)
    if saved.get("refresh_token"):
        try:
            await google_post(GOOGLE_REVOKE, {"token": saved["refresh_token"]})
        except Exception:  # noqa: BLE001 - revoked already, or offline: the local token goes anyway
            pass
    try:
        (_gdir() / f"{slug}.json").unlink()
    except OSError:
        pass


_FID = re.compile(r"^[\w-]{10,100}$")


async def drive_meta(slug: str, fid: str) -> Tuple[dict, str, str]:
    """(file info, access token, error) for one picked file: it must be a photo of a sane size."""
    if not _FID.match(fid or ""):
        return {}, "", "Mã ảnh Drive không hợp lệ."
    tok, err = await access_token(slug)
    if err:
        return {}, "", err
    st, body, _ct = await google_get(f"{DRIVE}/files/{fid}", tok, {"fields": "id,name,mimeType,size",
                                                                   "supportsAllDrives": "true"})
    if st != 200:
        return {}, "", "Không mở được ảnh trên Drive (ảnh phải được chọn qua nút Chọn từ Google Drive)."
    meta = json.loads(body)
    if not str(meta.get("mimeType") or "").startswith("image/"):
        return {}, "", f"\"{meta.get('name')}\" không phải ảnh."
    if int(meta.get("size") or 0) > MAX_DRIVE_PHOTO:
        return {}, "", f"Ảnh \"{meta.get('name')}\" quá lớn (tối đa 15 MB)."
    return meta, tok, ""


async def drive_fetch(slug: str, ids: List[str]) -> Tuple[List[dict], str]:
    """The bytes of the picked Drive photos, in memory only: [{id, ten, bytes, mime}]."""
    out = []
    for fid in ids:
        meta, tok, err = await drive_meta(slug, fid)
        if err:
            return [], err
        st, body, ct = await google_get(f"{DRIVE}/files/{fid}", tok, {"alt": "media", "supportsAllDrives": "true"})
        if st != 200 or not body:
            return [], f"Không tải được ảnh \"{meta.get('name')}\" từ Drive."
        out.append({"id": fid, "ten": str(meta.get("name") or "anh.jpg")[:120], "bytes": body,
                    "mime": meta.get("mimeType") or ct or "image/jpeg"})
    return out, ""


# ---------------------------------------------------------------- routes
def register(app, opened, bad) -> None:
    def owner(request: Request) -> bool:
        return sc._owner(request)

    # 1. Zalo of the salon: status + the two switches the salon owns
    @app.get("/salon/api/{slug}/zalo-salon")
    def _zalo_status(request: Request, slug: str):
        d, r = opened(request, slug)
        if r:
            return r
        items, done_today = sc.care_list(d)
        count: Dict[str, int] = {}
        for x in items:
            count[x["loai"]] = count.get(x["loai"], 0) + 1
        return {"ok": True, "nick": assistant_view(d), "nhom_bao": sc._zalo_target(d),
                "phan_nan_bat": bool(sc.complaint_settings(d).get("bat")),
                "doc_khach": bool(d.get("tro_ly_doc_khach")), "dong_bo": d.get("tro_ly_dong_bo") or {},
                "tu_gui": auto_settings(d), "hom_nay": count, "da_gui_hom_nay": done_today,
                "ten_loai": {k: v["ten"] for k, v in sc.CARE_DEFAULT.items()}, "chu": owner(request)}

    @app.post("/salon/api/{slug}/zalo-salon/tro-ly")
    async def _zalo_assistant(request: Request, slug: str):
        d, r = opened(request, slug)
        if r:
            return r
        body = await sb._json_body(request)
        cid = str(body.get("conn_id") or "")
        if cid not in {n["id"] for n in sc.salon_nicks(d)}:
            return bad("Nick Zalo này chưa được giao cho salon.", 403)
        b = nick_bot(cid)
        if not b or not b.get("id"):
            return bad("Nick này chưa có trợ lý. Nhắn anh Huy tạo trợ lý cho nick.", 404)
        patch: Dict[str, Any] = {}
        if "che_do" in body:
            if body["che_do"] not in ("chon", "nhom"):
                return bad("Chế độ không hợp lệ.")
            if b.get("audience") == "all" and not owner(request):
                return bad("Trợ lý đang trả lời cả nhóm do anh Huy cài, nhắn anh Huy để đổi.", 403)
            patch["audience"] = body["che_do"]
        if "nhan_ket_ban" in body:
            patch["nhan_ket_ban"] = body.get("nhan_ket_ban") is True
        if not patch:
            return bad("Không có gì để đổi.")
        ok, err = bot_update(b["id"], patch)
        if not ok:
            return bad(err or "Không lưu được.")
        return {"ok": True, "nick": assistant_view(d)}

    @app.post("/salon/api/{slug}/zalo-salon/doc-khach")
    async def _zalo_read_customers(request: Request, slug: str):
        if (r := sb._refused(request, slug)):
            return r
        body = await sb._json_body(request)
        with sb._LOCK:
            d = sb._load(slug)
            if d is None:
                return sb._no_salon()
            d["tro_ly_doc_khach"] = body.get("bat") is True
            sb._save(slug, d)
        _SYNCING[slug] = time.time()
        stat = await sync_docs(slug)
        return {"ok": True, "doc_khach": bool(body.get("bat") is True), "dong_bo": stat}

    @app.post("/salon/api/{slug}/zalo-salon/phan-nan")
    async def _zalo_complaints(request: Request, slug: str):
        if (r := sb._refused(request, slug)):
            return r
        body = await sb._json_body(request)
        with sb._LOCK:
            d = sb._load(slug)
            if d is None:
                return sb._no_salon()
            err = sc.save_complaint_settings(d, {"bat": body.get("bat") is True})
            if err:
                return bad(err)
            sb._save(slug, d)
        sc._SALON_OF["at"] = 0.0
        return {"ok": True}

    # 3. auto-send settings
    @app.post("/salon/api/{slug}/tu-gui")
    async def _auto(request: Request, slug: str):
        if (r := sb._refused(request, slug)):
            return r
        body = await sb._json_body(request)
        with sb._LOCK:
            d = sb._load(slug)
            if d is None:
                return sb._no_salon()
            err = save_auto_settings(d, body)
            if err:
                return bad(err)
            sb._save(slug, d)
        return {"ok": True, "tu_gui": auto_settings(d)}

    @app.get("/salon/api/{slug}/tu-gui/nhat-ky")
    def _auto_log(request: Request, slug: str):
        d, r = opened(request, slug)
        if r:
            return r
        return {"ok": True, "nhat_ky": (d.get("tu_gui_nhat_ky") or [])[:100], "bo_qua": _skipped(d)}

    # 4. care results
    @app.get("/salon/api/{slug}/ket-qua-cham")
    def _results(request: Request, slug: str, start: str = Query("", alias="tu"), end: str = Query("", alias="den")):
        d, r = opened(request, slug)
        if r:
            return r
        start, end = sc._range(start, end)
        return {"ok": True, **care_results(d, start, end)}

    # 5. Google Drive
    @app.get("/salon/api/{slug}/drive")
    def _drive(request: Request, slug: str):
        d, r = opened(request, slug)
        if r:
            return r
        return {"ok": True, **drive_status(slug, owner(request), request)}

    @app.post("/salon/api/{slug}/drive/ung-dung")
    async def _drive_app(request: Request, slug: str):
        if (r := sb._refused(request, slug)):
            return r
        if not owner(request):
            return bad("Chỉ anh Huy cài ứng dụng Google.", 403)
        err = save_app_cfg(await sb._json_body(request), request)
        if err:
            return bad(err)
        return {"ok": True, **drive_status(slug, True, request)}

    @app.get("/salon/api/{slug}/drive/ket-noi")
    def _drive_connect(request: Request, slug: str):
        d, r = opened(request, slug)
        if r:
            return r
        url, err = auth_url(slug)
        return bad(err) if err else {"ok": True, "url": url}

    @app.get(CALLBACK)
    async def _drive_back(code: str = "", state: str = "", error: str = ""):
        """Google sends the browser back here. Public path: the one-time `state` (10 minutes) names the salon."""
        if error:
            slug, _exp = _STATES.pop(state or "", ("", 0.0))
            return RedirectResponse(f"/salon?s={slug}&drive=huy#dangbai" if slug else "/salon#dangbai", 303)
        slug, err = await finish_auth(code, state)
        q = "drive=ok" if not err else "drive_loi=" + quote(err[:200])
        return RedirectResponse(f"/salon?{'s=' + slug + '&' if slug else ''}{q}#dangbai", 303)

    @app.get("/salon/api/{slug}/drive/token")
    async def _drive_token(request: Request, slug: str):
        """A short-lived token for the Google Picker in the salon's browser: the salon's own Drive, scope drive.file."""
        d, r = opened(request, slug)
        if r:
            return r
        tok, err = await access_token(slug)
        if err:
            return bad(err)
        cfg = app_cfg()
        return {"ok": True, "access_token": tok, "api_key": cfg.get("api_key") or "", "app_id": cfg.get("app_id") or "",
                "client_id": cfg.get("client_id") or ""}

    @app.get("/salon/api/{slug}/drive/anh/{fid}")
    async def _drive_photo(request: Request, slug: str, fid: str):
        d, r = opened(request, slug)
        if r:
            return r
        meta, tok, err = await drive_meta(slug, fid)
        if err:
            return bad(err, 404)
        st, body, ct = await google_get(f"{DRIVE}/files/{fid}", tok, {"alt": "media", "supportsAllDrives": "true"})
        if st != 200:
            return bad("Không tải được ảnh từ Drive.", 502)
        return Response(body, media_type=meta.get("mimeType") or ct or "image/jpeg",
                        headers={"Cache-Control": "private, max-age=3600"})

    @app.post("/salon/api/{slug}/drive/ngat")
    async def _drive_off(request: Request, slug: str):
        if (r := sb._refused(request, slug)):
            return r
        await disconnect(slug)
        return {"ok": True}

    @app.on_event("startup")
    async def _start():
        asyncio.get_running_loop().create_task(_loop())
