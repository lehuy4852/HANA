"""Salon booking book + public salon web (2026-12-04, first customer: Ngọc Trần Hair).

One salon = one slug (e.g. ngoc-tran). Each salon has:
- a public web at /w/<slug>/ (files in salon_sites/<slug>/; a copy in STATE_DIR/salon/sites/<slug>/ wins when present);
- its own domain (e.g. ngoctranhair.vn): `SalonDomain` rewrites "/x" on that host to "/w/<slug>/x", so the salon
  domain only ever reaches the salon web and never an admin page of Hana;
- a booking book: the web asks for busy times and sends bookings here; reception works it on /lich-hen (owner session).

The Host header comes from the visitor, so it NEVER grants anything: it only picks which salon web to show, and all of
/w/ is public already. /w/ returns busy times only (no names, no phone numbers) and takes rate-limited bookings.

Stored keys (the JSON file, the web's request fields, the owner API fields) stay as they are: they are a contract with
the salon web and with saved data, not code names.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import threading
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional
from zoneinfo import ZoneInfo

from fastapi import Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.middleware import Middleware

import bot_shield
import config as cfgmod

TZ = ZoneInfo("Asia/Ho_Chi_Minh")
SITES_REPO = Path(__file__).resolve().parent.parent / "salon_sites"
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,40}$")
_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_PHONE_RE = re.compile(r"^0\d{9}$")
STATES = ("moi", "da_den", "xong", "khong_den", "huy")
FREEING_STATES = ("huy", "khong_den")      # a booking in these states no longer holds the stylist's time
SOURCES = ("web", "quay", "dien_thoai", "page", "zalo")
VOICES = ("vi-VN-HoaiMyNeural", "vi-VN-NamMinhNeural")

_LOCK = threading.RLock()
_BOOKINGS_BY_IP: Dict[str, List[float]] = {}
_HOST_CACHE: Dict[str, Any] = {"ts": 0.0, "map": {}}


@dataclass
class SalonDeps:
    notify: Callable[[str], Awaitable[Any]]                 # the owner's bell + phone push
    tts: Callable[[str, str, str], Awaitable[bytes]]        # (text, voice, rate) -> mp3
    page_path: Path                                         # dashboard/lich-hen.html
    client_ip: Callable[[Request], str]


_DEPS: Optional[SalonDeps] = None


# ---------------------------------------------------------------- storage
def _dir() -> Path:
    return Path(cfgmod.STATE_DIR) / "salon"


def _path(slug: str) -> Path:
    return _dir() / f"{slug}.json"


def _site_dir(slug: str) -> Optional[Path]:
    for d in (_dir() / "sites" / slug, SITES_REPO / slug):
        if (d / "index.html").is_file():
            return d
    return None


def _seed(slug: str) -> Optional[dict]:
    try:
        data = json.loads((SITES_REPO / slug / "salon.json").read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:  # noqa: BLE001
        return None


def _slugs() -> List[str]:
    out = set()
    try:
        for p in SITES_REPO.iterdir():
            if p.is_dir() and _SLUG_RE.match(p.name) and (p / "salon.json").is_file():
                out.add(p.name)
    except OSError:
        pass
    try:
        for p in _dir().glob("*.json"):
            if _SLUG_RE.match(p.stem):
                out.add(p.stem)
    except OSError:
        pass
    return sorted(out)


def _load(slug: str) -> Optional[dict]:
    if not _SLUG_RE.match(slug or ""):
        return None
    with _LOCK:
        p = _path(slug)
        if p.is_file():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    data.setdefault("lich", [])
                    return data
            except Exception:  # noqa: BLE001 - a broken file: never overwrite it, report no salon
                return None
        seed = _seed(slug)
        if seed is None:
            return None
        seed["slug"] = slug
        seed.setdefault("lich", [])
        return seed


def _save(slug: str, data: dict) -> None:
    with _LOCK:
        p = _path(slug)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, p)
        _HOST_CACHE["ts"] = 0.0


def host_map() -> Dict[str, str]:
    """{domain: slug} of every salon, cached 30 seconds."""
    now = time.time()
    if now - _HOST_CACHE["ts"] < 30:
        return _HOST_CACHE["map"]
    m: Dict[str, str] = {}
    for slug in _slugs():
        for h in (_load(slug) or {}).get("domains") or []:
            h = str(h or "").strip().lower()
            if h:
                m[h] = slug
    _HOST_CACHE.update(ts=now, map=m)
    return m


def _host_of(scope) -> str:
    for k, v in scope.get("headers") or []:
        if k == b"host":
            return v.decode("latin-1").split(":")[0].strip().lower()
    return ""


def is_salon_host(host: str) -> bool:
    return bool(host) and host in host_map()


def is_indexable_salon_host(host: str) -> bool:
    """A salon domain search engines may read: only once the salon turned "cho_google" on (its web is final).
    Until then BotShield treats it like any Hana host (noindex, crawlers refused), so a draft web is never indexed."""
    slug = host_map().get(host) if host else None
    return bool(slug) and bool((_load(slug) or {}).get("cho_google"))


class SalonDomain:
    """ASGI middleware: a salon's own domain serves that salon's web only (see the module docstring).

    Sits right INSIDE BotShield (which must stay outermost) and before every other gate, so _auth_guard sees the
    rewritten /w/<slug>/ path, which is public, and no other route of Hana is reachable through the salon domain."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http":
            slug = host_map().get(_host_of(scope))
            if slug:
                new = f"/w/{slug}{scope.get('path') or '/'}"
                scope = {**scope, "path": new, "raw_path": new.encode("utf-8")}
        await self.app(scope, receive, send)


# ---------------------------------------------------------------- times
def _minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def _hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _now() -> datetime:
    return datetime.now(TZ)


def _stylist(d: dict, sid: str) -> Optional[dict]:
    return next((t for t in d.get("tho") or [] if t.get("id") == sid), None)


def _busy(d: dict, stylist: str, day: str, skip_id: str = "") -> List[tuple]:
    out = []
    for b in d.get("lich") or []:
        if b.get("tho") == stylist and b.get("ngay") == day and b.get("trang_thai") not in FREEING_STATES \
                and b.get("id") != skip_id:
            start = _minutes(b["gio"])
            out.append((start, start + int(b.get("phut") or 60)))
    return out


def _check_slot(d: dict, stylist: str, day: str, at: str, length: int, *, public: bool, skip_id: str = "") -> str:
    """"" when the slot can be booked, otherwise the reason (a sentence for people)."""
    st = _stylist(d, stylist)
    if not st:
        return "Không tìm thấy thợ này."
    if not _DATE_RE.match(day or "") or not _TIME_RE.match(at or ""):
        return "Ngày giờ không hợp lệ."
    try:
        when = date.fromisoformat(day)
    except ValueError:
        return "Ngày không hợp lệ."
    if not 10 <= length <= 600:
        return "Thời lượng không hợp lệ."
    start = _minutes(at)
    now = _now()
    if public:
        if when < now.date() or when > now.date() + timedelta(days=int(d.get("so_ngay") or 14)):
            return "Ngày này chưa mở đặt lịch."
        if (when.weekday() + 1) % 7 in (st.get("ngay_nghi") or []):       # stored as JS getDay(): 0 = Sunday
            return "Thợ nghỉ ngày này, vui lòng chọn ngày khác."
        if start < _minutes(d.get("mo_cua") or "09:00") or start + length > _minutes(d.get("dong_cua") or "20:00"):
            return "Giờ này salon chưa mở cửa hoặc đã đóng cửa."
        if when == now.date() and start < now.hour * 60 + now.minute + 30:
            return "Giờ này đã qua, vui lòng chọn giờ khác."
    if any(start < b and start + length > a for a, b in _busy(d, stylist, day, skip_id)):
        return "Giờ bạn chọn vừa có khách khác đặt. Vui lòng chọn giờ khác."
    return ""


def _clean(v: Any, n: int) -> str:
    return re.sub(r"[\x00-\x1f<>]", " ", str(v or "")).strip()[:n]


def _new_code(d: dict) -> str:
    taken = {b.get("ma") for b in d.get("lich") or []}
    while True:
        code = "NT" + "".join(secrets.choice("0123456789") for _ in range(6))
        if code not in taken:
            return code


def _create(d: dict, order: dict, source: str) -> dict:
    b = {
        "id": secrets.token_hex(6), "ma": _new_code(d),
        "tho": order["tho"], "dich_vu": _clean(order.get("dich_vu"), 80), "phut": int(order["phut"]),
        "ngay": order["ngay"], "gio": order["gio"],
        "ten": _clean(order.get("ten"), 60), "sdt": re.sub(r"\D", "", str(order.get("sdt") or ""))[:11],
        "ghi_chu": _clean(order.get("ghi_chu"), 300),
        "nguon": source if source in SOURCES else "quay", "trang_thai": "moi",
        # A booking the customer made on the web waits for reception to hear it; one reception wrote is known already.
        "da_nghe": source != "web",
        "tao_luc": int(time.time()), "cap_nhat": int(time.time()),
    }
    d.setdefault("lich", []).append(b)
    cutoff = (_now().date() - timedelta(days=400)).isoformat()      # keep the file small
    d["lich"] = [x for x in d["lich"] if str(x.get("ngay") or "") >= cutoff]
    return b


def _weekday_name(day: str) -> str:
    when = date.fromisoformat(day)
    return "Chủ nhật" if when.weekday() == 6 else f"Thứ {when.weekday() + 2}"


def _alert_text(d: dict, b: dict) -> str:
    st = _stylist(d, b["tho"]) or {}
    when = date.fromisoformat(b["ngay"])
    phone = b.get("sdt") or ""
    return (f"🔔 Lịch hẹn mới từ web {d.get('ten') or ''}\n"
            f"Khách: {b['ten']} · {phone[:4]} {phone[4:7]} {phone[7:]}\n"
            f"Dịch vụ: {b['dich_vu']}\n"
            f"Thời gian: {b['gio']}, {_weekday_name(b['ngay'])} {when.day}/{when.month}\n"
            f"Thợ: {st.get('ten') or b['tho']}\n"
            + (f"Ghi chú: {b['ghi_chu']}\n" if b.get("ghi_chu") else "")
            + f"Mã: {b['ma']}")


def _ip_allowed(ip: str) -> bool:
    now = time.time()
    with _LOCK:
        stamps = [t for t in _BOOKINGS_BY_IP.get(ip, []) if now - t < 3600]
        if len(stamps) >= 6:
            _BOOKINGS_BY_IP[ip] = stamps
            return False
        stamps.append(now)
        _BOOKINGS_BY_IP[ip] = stamps
        if len(_BOOKINGS_BY_IP) > 5000:
            _BOOKINGS_BY_IP.clear()
    return True


# ---------------------------------------------------------------- public web
def _site_file(slug: str, rel: str) -> Optional[Path]:
    root = _site_dir(slug)
    if root is None:
        return None
    rel = rel.lstrip("/")
    if not rel or rel.endswith("/"):
        rel += "index.html"
    if rel == "salon.json" or any(part.startswith(".") for part in rel.split("/")):
        return None
    p = (root / rel).resolve()
    try:
        p.relative_to(root.resolve())
    except ValueError:
        return None
    return p if p.is_file() else None


def _home_page(p: Path) -> HTMLResponse:
    html = p.read_text(encoding="utf-8")
    # The web ships in 'demo' mode (made-up busy times). Here it switches to real data, pointed at its own api door.
    html = html.replace("CHE_DO: 'demo'", "CHE_DO: 'that'").replace("URL_API: ''", "URL_API: 'api'")
    return HTMLResponse(html, headers={"Cache-Control": "no-cache"})


async def _public_api(request: Request, slug: str):
    d = _load(slug)
    if d is None:
        return JSONResponse({"ok": False, "lyDo": "Không tìm thấy salon."}, status_code=404)
    if request.method == "GET":
        q = request.query_params
        if q.get("hanh_dong") != "lich_ban":
            return JSONResponse({"ok": False}, status_code=400)
        stylist, day = q.get("tho", ""), q.get("ngay", "")
        if not _stylist(d, stylist) or not _DATE_RE.match(day):
            return {"ban": []}
        return {"ban": [{"bd": _hhmm(a), "kt": _hhmm(b)} for a, b in sorted(_busy(d, stylist, day))]}
    raw = await request.body()
    if len(raw) > 4000:
        return JSONResponse({"ok": False, "lyDo": "Dữ liệu quá dài."}, status_code=413)
    try:
        order = json.loads(raw.decode("utf-8") or "{}")
    except Exception:  # noqa: BLE001
        return JSONResponse({"ok": False, "lyDo": "Dữ liệu không hợp lệ."}, status_code=400)
    if not isinstance(order, dict) or order.get("hanh_dong") != "dat_lich":
        return JSONResponse({"ok": False, "lyDo": "Yêu cầu không hợp lệ."}, status_code=400)
    name = _clean(order.get("ten"), 60)
    phone = re.sub(r"\D", "", str(order.get("sdt") or ""))
    if not name:
        return {"ok": False, "lyDo": "Vui lòng nhập họ tên."}
    if not _PHONE_RE.match(phone):
        return {"ok": False, "lyDo": "Số điện thoại gồm 10 số, bắt đầu bằng 0."}
    # The duration comes from the salon's own service list when the name matches; the browser's number is not trusted.
    service_name = _clean(order.get("dichVu"), 80)
    service = next((x for x in d.get("dich_vu") or [] if x.get("ten") == service_name), None)
    try:
        length = int(service["phut"]) if service else int(order.get("phut") or 0)
    except (TypeError, ValueError):
        length = 0
    ip = _DEPS.client_ip(request) if _DEPS else ""
    if not _ip_allowed(ip):
        return {"ok": False, "lyDo": "Bạn đã đặt nhiều lịch liên tiếp. Vui lòng gọi hotline để được hỗ trợ."}
    with _LOCK:
        d = _load(slug) or d
        today = _now().date().isoformat()
        upcoming = [b for b in d.get("lich") or [] if b.get("sdt") == phone and b.get("ngay", "") >= today
                    and b.get("trang_thai") not in FREEING_STATES]
        if len(upcoming) >= 3:
            return {"ok": False, "lyDo": "Số điện thoại này đã có 3 lịch sắp tới. Vui lòng gọi hotline để đổi lịch."}
        reason = _check_slot(d, str(order.get("tho") or ""), str(order.get("ngay") or ""), str(order.get("gio") or ""),
                             length, public=True)
        if reason:
            return {"ok": False, "lyDo": reason}
        b = _create(d, {"tho": order["tho"], "dich_vu": service_name or "Dịch vụ", "phut": length,
                        "ngay": order["ngay"], "gio": order["gio"], "ten": name, "sdt": phone,
                        "ghi_chu": order.get("ghiChu")}, "web")
        _save(slug, d)
    if _DEPS is not None:
        try:
            await _DEPS.notify(_alert_text(d, b))
        except Exception:  # noqa: BLE001 - a missed alert must never undo a booking the customer already made
            pass
    return {"ok": True, "ma": b["ma"]}


async def _serve_web(request: Request, slug: str, rel: str = ""):
    if not _SLUG_RE.match(slug or ""):
        return Response(status_code=404)
    if rel == "api":
        return await _public_api(request, slug)
    if request.method != "GET":
        return Response(status_code=405)
    if rel == "robots.txt" and is_salon_host(_host_of(request.scope)):
        if is_indexable_salon_host(_host_of(request.scope)):
            return Response("User-agent: *\nAllow: /\n", media_type="text/plain")
        return Response(bot_shield.robots_txt(), media_type="text/plain")
    p = _site_file(slug, rel)
    if p is None:
        return HTMLResponse("<h3>Không tìm thấy trang.</h3>", status_code=404)
    if p.name == "index.html":
        return _home_page(p)
    return FileResponse(p, headers={"Cache-Control": "public, max-age=86400"})


# ---------------------------------------------------------------- owner pages (owner session)
def _public_settings(d: dict) -> dict:
    return {k: d.get(k) for k in ("slug", "ten", "domains", "mo_cua", "dong_cua", "buoc", "so_ngay", "giong",
                                  "cho_google", "tho", "dich_vu")}


def _edit_booking(d: dict, bid: str, body: dict) -> tuple:
    b = next((x for x in d.get("lich") or [] if x.get("id") == bid), None)
    if b is None:
        return None, "Không tìm thấy lịch."
    if "trang_thai" in body:
        if body["trang_thai"] not in STATES:
            return None, "Trạng thái không hợp lệ."
        b["trang_thai"] = body["trang_thai"]
    if body.get("da_nghe") is True:
        b["da_nghe"] = True
    changes = {k: body[k] for k in ("tho", "ngay", "gio", "phut") if k in body}
    if changes:
        target = {"tho": b["tho"], "ngay": b["ngay"], "gio": b["gio"], "phut": b["phut"], **changes}
        try:
            target["phut"] = int(target["phut"])
        except (TypeError, ValueError):
            return None, "Thời lượng không hợp lệ."
        reason = _check_slot(d, target["tho"], target["ngay"], target["gio"], target["phut"], public=False,
                             skip_id=bid)
        if reason:
            return None, reason
        b.update(target)
    for k, n in (("ghi_chu", 300), ("ten", 60), ("dich_vu", 80)):
        if k in body:
            b[k] = _clean(body[k], n)
    if "sdt" in body:
        b["sdt"] = re.sub(r"\D", "", str(body["sdt"] or ""))[:11]
    b["cap_nhat"] = int(time.time())
    return b, ""


async def _json_body(request: Request) -> dict:
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return {}
    return body if isinstance(body, dict) else {}


def _no_salon():
    return JSONResponse({"error": "Không tìm thấy salon."}, status_code=404)


def register(app, deps: SalonDeps):
    global _DEPS
    _DEPS = deps
    # Right inside BotShield, which stays outermost (test_bot_shield.py pins that).
    at = next((i + 1 for i, m in enumerate(app.user_middleware) if m.cls is bot_shield.BotShield), 0)
    app.user_middleware.insert(at, Middleware(SalonDomain))
    # A final salon web is meant to be found on search engines: BotShield neither tags nor blocks its own domain
    # once the salon switched "cho_google" on. A draft web stays hidden.
    bot_shield.public_site_host = is_indexable_salon_host

    @app.api_route("/w/{slug}", methods=["GET"])
    async def _w_root(slug: str):
        return RedirectResponse(f"/w/{slug}/", status_code=301)

    @app.api_route("/w/{slug}/{rel:path}", methods=["GET", "POST"])
    async def _w(request: Request, slug: str, rel: str = ""):
        return await _serve_web(request, slug, rel)

    @app.get("/lich-hen")
    def _bookings_page():
        return FileResponse(deps.page_path, headers={"Cache-Control": "no-store"})

    @app.get("/salon/api/ds")
    def _list_salons():
        return {"salon": [{"slug": s, "ten": (_load(s) or {}).get("ten") or s} for s in _slugs()]}

    @app.get("/salon/api/{slug}/lich")
    def _view(slug: str, start: str = Query("", alias="tu"), end: str = Query("", alias="den")):
        d = _load(slug)
        if d is None:
            return _no_salon()
        start = start if _DATE_RE.match(start) else _now().date().isoformat()
        end = end if _DATE_RE.match(end) else start
        items = [b for b in d.get("lich") or [] if start <= b.get("ngay", "") <= end]
        unheard = [b for b in d.get("lich") or [] if not b.get("da_nghe")]
        return {"cai_dat": _public_settings(d), "lich": items, "chua_nghe": unheard,
                "bay_gio": _now().strftime("%Y-%m-%d %H:%M")}

    @app.post("/salon/api/{slug}/lich")
    async def _add(slug: str, request: Request):
        body = await _json_body(request)
        with _LOCK:
            d = _load(slug)
            if d is None:
                return _no_salon()
            try:
                length = int(body.get("phut") or 0)
            except (TypeError, ValueError):
                length = 0
            if not _clean(body.get("ten"), 60):
                return JSONResponse({"error": "Nhập tên khách."}, status_code=400)
            reason = _check_slot(d, str(body.get("tho") or ""), str(body.get("ngay") or ""),
                                 str(body.get("gio") or ""), length, public=False)
            if reason:
                return JSONResponse({"error": reason}, status_code=409)
            b = _create(d, {**body, "phut": length}, str(body.get("nguon") or "quay"))
            _save(slug, d)
        return {"ok": True, "lich": b}

    @app.post("/salon/api/{slug}/lich/{bid}")
    async def _edit(slug: str, bid: str, request: Request):
        body = await _json_body(request)
        with _LOCK:
            d = _load(slug)
            if d is None:
                return _no_salon()
            b, err = _edit_booking(d, bid, body)
            if err:
                return JSONResponse({"error": err}, status_code=409)
            _save(slug, d)
        return {"ok": True, "lich": b}

    @app.post("/salon/api/{slug}/da-nghe-het")
    def _heard_all(slug: str):
        with _LOCK:
            d = _load(slug)
            if d is None:
                return _no_salon()
            for b in d.get("lich") or []:
                b["da_nghe"] = True
            _save(slug, d)
        return {"ok": True}

    @app.post("/salon/api/{slug}/cai-dat")
    async def _settings(slug: str, request: Request):
        body = await _json_body(request)
        with _LOCK:
            d = _load(slug)
            if d is None:
                return _no_salon()
            if body.get("giong") in VOICES:
                d["giong"] = body["giong"]
            if isinstance(body.get("cho_google"), bool):
                d["cho_google"] = body["cho_google"]
                _HOST_CACHE["ts"] = 0.0
            for k in ("mo_cua", "dong_cua"):
                if _TIME_RE.match(str(body.get(k) or "")):
                    d[k] = body[k]
            _save(slug, d)
        return {"ok": True, "cai_dat": _public_settings(d)}

    @app.get("/salon/api/{slug}/doc")
    async def _speak(slug: str, text: str = "", voice: str = Query("", alias="giong")):
        """Spoken alert of a new booking for reception (Edge TTS, free), independent of Hana's own voice setting."""
        d = _load(slug) or {}
        text = _clean(text, 400)
        if not text:
            return Response(status_code=400)
        if voice not in VOICES:
            voice = d.get("giong") if d.get("giong") in VOICES else VOICES[0]
        audio = b""
        for _attempt in range(2):      # Edge sometimes misses one network beat: try once more
            try:
                audio = await deps.tts(text, voice, "+0%")
                if audio:
                    break
            except Exception:  # noqa: BLE001
                audio = b""
        if not audio:                  # the browser then falls back to the computer's own voice
            return Response(status_code=502)
        return Response(audio, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})
