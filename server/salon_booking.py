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
import staff_accounts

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
    # Salon accounts (2026-12-04): a staff account tied to one salon (staff_accounts.py, field "salon").
    staff_of: Optional[Callable[[Request], Optional[dict]]] = None   # the staff account of this request, or None
    owner_ok: Optional[Callable[[Request], bool]] = None             # True for the owner's browser session
    account_page: Optional[Path] = None                              # dashboard/salon.html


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
                    if _upgrade(slug, data):
                        _save(slug, data)
                    return data
            except Exception:  # noqa: BLE001 - a broken file: never overwrite it, report no salon
                return None
        seed = _seed(slug)
        if seed is None:
            return None
        seed["slug"] = slug
        seed.setdefault("lich", [])
        return seed


# Stylists of a salon's first web, whose made-up weekly days off (one per stylist) were never real. 2026-12-16.
_DEMO_DAYS_OFF = {"ngoc-tran": {"duonghieu": [1], "thang": [2], "anh": [3], "hien": [4], "beu": [5], "hieu": [6]}}
_OLD_SEED_SERVICES = {"ngoc-tran": {"cat", "nhuom", "uon", "phuchoi", "goi", "sukien"}}


def _upgrade(slug: str, d: dict) -> bool:
    """Bring a saved salon up to a newer web of its own ("ban_web" in salon_sites/<slug>/salon.json). True if changed.

    The new web brings the salon's real team, services, prices and hours. What the salon set in Hana stays: a
    stylist's real days off and shifts, hidden flags, an uploaded photo, a hotline, its own hours; services and
    stylists the salon added itself are kept after the new ones. Old bookings keep their own names and durations."""
    seed = _seed(slug) or {}
    want = int(seed.get("ban_web") or 0)
    if want <= int(d.get("ban_web") or 0):
        return False
    demo = _DEMO_DAYS_OFF.get(slug, {})
    old_tho = {t.get("id"): t for t in d.get("tho") or []}
    tho = []
    for t in seed.get("tho") or []:
        t = dict(t)
        live = old_tho.pop(t.get("id"), None) or {}
        days = live.get("ngay_nghi") or []
        if days and not (days == demo.get(t["id"]) and not live.get("ca")):
            t["ngay_nghi"] = days
        if live.get("ca"):
            t["ca"] = live["ca"]
        if live.get("an"):
            t["an"] = True
        if str(live.get("anh") or "").startswith("media/"):
            t["anh"] = live["anh"]
        tho.append(t)
    d["tho"] = tho + list(old_tho.values())
    old_dv = {x.get("id"): x for x in d.get("dich_vu") or []}
    dv = []
    for x in seed.get("dich_vu") or []:
        x = dict(x)
        live = old_dv.pop(x.get("id"), None) or {}
        if live.get("an"):
            x["an"] = True
        dv.append(x)
    seeded = _OLD_SEED_SERVICES.get(slug, set())
    d["dich_vu"] = dv + [x for k, x in old_dv.items() if k not in seeded]
    for k in ("hotline", "nhan_cuoi"):
        if not d.get(k) and seed.get(k):
            d[k] = seed[k]
    if isinstance(d.get("lich_tuan"), list):
        for w in d["lich_tuan"]:
            if isinstance(w, dict) and w.get("dong") == "20:00" and seed.get("dong_cua"):
                w["dong"] = seed["dong_cua"]
        lo, hi = _outer_hours(d)
        d["mo_cua"], d["dong_cua"] = _hhmm(lo), _hhmm(hi)
    elif d.get("dong_cua") in (None, "", "20:00"):
        d["mo_cua"], d["dong_cua"] = seed.get("mo_cua") or d.get("mo_cua"), seed.get("dong_cua") or "20:00"
    d["ban_web"] = want
    return True


def _last_start(d: dict) -> Optional[int]:
    """Latest time a customer may START (minutes), even when the service runs past closing; None = must end by closing."""
    v = str(d.get("nhan_cuoi") or "")
    return _minutes(v) if _TIME_RE.match(v) else None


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


def _js_dow(day: str) -> int:
    """Weekday in the web's convention (JS getDay): 0 = Sunday ... 6 = Saturday."""
    return (date.fromisoformat(day).weekday() + 1) % 7


def _week(d: dict) -> List[dict]:
    """Opening hours per weekday (index = JS getDay). Salons saved before this field: every day mo_cua..dong_cua."""
    base = {"nghi": False, "mo": d.get("mo_cua") or "09:00", "dong": d.get("dong_cua") or "20:00"}
    week = d.get("lich_tuan")
    if not isinstance(week, list) or len(week) != 7:
        return [dict(base) for _ in range(7)]
    out = []
    for x in week:
        x = x if isinstance(x, dict) else {}
        opens = x.get("mo") if _TIME_RE.match(str(x.get("mo") or "")) else base["mo"]
        closes = x.get("dong") if _TIME_RE.match(str(x.get("dong") or "")) else base["dong"]
        out.append({"nghi": bool(x.get("nghi")), "mo": opens, "dong": closes})
    return out


def _outer_hours(d: dict) -> tuple:
    """(earliest opening, latest closing) over the open weekdays: the frame the web draws its time grid in."""
    open_days = [w for w in _week(d) if not w["nghi"]] or _week(d)
    return min(_minutes(w["mo"]) for w in open_days), max(_minutes(w["dong"]) for w in open_days)


def _day_window(d: dict, day: str, stylist: str) -> Optional[tuple]:
    """(start, end) minutes this stylist takes customers on this day, or None when they (or the salon) are off.

    Combines the salon's weekly hours, the stylist's weekly day off, their shift on that weekday (morning / afternoon,
    split at "gio_giua"), and one-off days off (whole salon or one stylist)."""
    st = _stylist(d, stylist)
    if not st or st.get("an"):
        return None
    dow = _js_dow(day)
    w = _week(d)[dow]
    if w["nghi"] or dow in (st.get("ngay_nghi") or []):
        return None
    for off in _offs(d):
        if off.get("ngay") == day and off.get("tho") in ("", None, stylist) and not _partial(off):
            return None
    start, end = _minutes(w["mo"]), _minutes(w["dong"])
    mid = _minutes(d.get("gio_giua")) if _TIME_RE.match(str(d.get("gio_giua") or "")) else 14 * 60
    shift = (st.get("ca") or {}).get(str(dow), "ca_ngay")
    if shift == "nghi":
        return None
    if shift == "sang":
        end = min(end, mid)
    elif shift == "chieu":
        start = max(start, mid)
    elif isinstance(shift, dict) and _TIME_RE.match(str(shift.get("tu") or "")) \
            and _TIME_RE.match(str(shift.get("den") or "")):
        start, end = max(start, _minutes(shift["tu"])), min(end, _minutes(shift["den"]))
    return (start, end) if end > start else None


def _offs(d: dict) -> List[dict]:
    """One-off absences: those planned on the Web salon page, plus reception's quick "busy now" taps ("ban_nhanh").
    The quick ones live in their own list so saving the Web salon page (which sends its whole list) never wipes a tap
    made meanwhile."""
    return list(d.get("nghi_dot_xuat") or []) + list(d.get("ban_nhanh") or [])


def _partial(off: dict) -> bool:
    """A one-off absence with a from/to time (busy 10:00-12:00) rather than the whole day."""
    return bool(_TIME_RE.match(str(off.get("tu") or "")) and _TIME_RE.match(str(off.get("den") or ""))
                and off["den"] > off["tu"])


def _gaps(d: dict, day: str, stylist: str) -> List[tuple]:
    """Busy stretches inside the stylist's working window that are not bookings: the weekly break of a custom shift,
    and one-off "busy from-to" entries (planned ahead, or a quick "busy 30 minutes" from reception)."""
    st = _stylist(d, stylist)
    if not st:
        return []
    out = []
    shift = (st.get("ca") or {}).get(str(_js_dow(day)))
    if isinstance(shift, dict) and _TIME_RE.match(str(shift.get("nghi_tu") or "")) \
            and _TIME_RE.match(str(shift.get("nghi_den") or "")) and shift["nghi_den"] > shift["nghi_tu"]:
        out.append((_minutes(shift["nghi_tu"]), _minutes(shift["nghi_den"])))
    for off in _offs(d):
        if off.get("ngay") == day and off.get("tho") in ("", None, stylist) and _partial(off):
            out.append((_minutes(off["tu"]), _minutes(off["den"])))
    return out


def _blocked(d: dict, stylist: str, day: str) -> List[tuple]:
    """Busy ranges the web must not offer: bookings, plus the time outside this stylist's window that day."""
    out = list(_busy(d, stylist, day))
    lo, hi = _outer_hours(d)
    window = _day_window(d, day, stylist)
    if window is None:
        out.append((lo, hi))
    else:
        out += _gaps(d, day, stylist)
        if window[0] > lo:
            out.append((lo, window[0]))
        if window[1] < hi:
            out.append((window[1], hi))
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
        window = _day_window(d, day, stylist)
        if window is None:
            return "Thợ nghỉ ngày này, vui lòng chọn ngày khác."
        last = _last_start(d)
        closing = _minutes(_week(d)[_js_dow(day)]["dong"])
        late_ok = last is not None and window[1] >= closing and start <= last
        if start < window[0] or (start + length > window[1] and not late_ok):
            return "Giờ này salon chưa mở cửa hoặc thợ không làm giờ này."
        if any(start < b and start + length > a for a, b in _gaps(d, day, stylist)):
            return "Thợ đang bận giờ này, vui lòng chọn giờ khác."
        if when == now.date() and start < now.hour * 60 + now.minute + 30:
            return "Giờ này đã qua, vui lòng chọn giờ khác."
    if any(start < b and start + length > a for a, b in _busy(d, stylist, day, skip_id)):
        return "Giờ bạn chọn vừa có khách khác đặt. Vui lòng chọn giờ khác."
    return ""


def _clean(v: Any, n: int) -> str:
    # 2026-12-04: quotes and backticks go too. Salon text lands in the public web's templates, served on the owner's
    # origin; a quote is the way out of an HTML attribute or a JS string there.
    return re.sub(r"[\x00-\x1f<>\"'`]", " ", str(v or "")).strip()[:n]


def _https(v: Any) -> str:
    """A link the web may put in href: https:// only (no javascript: or data:)."""
    url = _clean(v, 200)
    return url if re.match(r"^https://[^\s]+$", url) else ""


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


_SITE_IMG_RE = re.compile(r"^images/[\w.-]+\.(jpg|jpeg|png|webp)$")
_MEDIA_IMG_RE = re.compile(r"^media/[a-f0-9]{12}\.(jpg|png|webp)$")


def _photo_ok(d: dict, url: Any) -> bool:
    """A picture the web may show: one shipped with the salon web, or a photo the salon uploaded (never a link)."""
    url = str(url or "")
    if _SITE_IMG_RE.match(url):
        return True
    return bool(_MEDIA_IMG_RE.match(url)) and url in {x.get("url") for x in d.get("anh") or []}


def _gallery(d: dict) -> List[dict]:
    """The hair works on the home page ("Tóc làm tại salon"), in order: [{url, an}].

    Until the salon saves this list, it is the web's own pictures with the salon's "thu_vien" uploads first."""
    have = d.get("mau_toc")
    if _works_saved(d):
        return [dict(x) for x in have]
    # Never saved: a salon file starts as a copy of its seed, so plain urls here are the seed's, not the salon's.
    plain = have if isinstance(have, list) else (_seed(str(d.get("slug") or "")) or {}).get("mau_toc") or []
    ups = [{"url": x["url"], "an": bool(x.get("an"))} for x in d.get("anh") or []
           if x.get("vi_tri") == "thu_vien" and x.get("loai") != "video" and x.get("url")]
    return ups + [{"url": str(u), "an": False} for u in plain if _SITE_IMG_RE.match(str(u))]


def _works_saved(d: dict) -> bool:
    """The salon saved its own hair works ({url, an} items); a seed has plain urls."""
    have = d.get("mau_toc")
    return isinstance(have, list) and all(isinstance(x, dict) for x in have)


def _products(d: dict) -> List[dict]:
    """The hair care products ("Chăm tóc tại nhà"): [{ten, hang, anh, mo_ta, gia, an}]."""
    if isinstance(d.get("san_pham"), list):
        return d["san_pham"]
    seed = _seed(str(d.get("slug") or "")) or {}
    return [dict(x) for x in seed.get("san_pham") or [] if isinstance(x, dict)]


def _has_section(d: dict, key: str) -> bool:
    """Whether this salon's web has the section at all (a web without it shows no editor for it)."""
    return isinstance(d.get(key), list) or key in (_seed(str(d.get("slug") or "")) or {})


def _web_config(d: dict) -> dict:
    """What the public web reads from Hana: names, prices, hours, pictures. Never a booking, a name or a phone number
    of a customer. The web keeps its own text for anything left empty here."""
    lo, hi = _outer_hours(d)
    week = _week(d)
    closed = [i for i, w in enumerate(week) if w["nghi"]]
    pics = [x for x in d.get("anh") or [] if not x.get("an") and x.get("url")]
    promo = d.get("khuyen_mai") or {}
    out = {
        "ten": d.get("ten") or "", "hotline": d.get("hotline") or "", "dia_chi": d.get("dia_chi") or "",
        "zalo": d.get("zalo") or "", "facebook": d.get("facebook") or "",
        "khuyen_mai": promo.get("chu") if promo.get("hien") else "",
        "mo_cua": _hhmm(lo), "dong_cua": _hhmm(hi), "nhan_cuoi": d.get("nhan_cuoi") or "", "buoc": int(d.get("buoc") or 30), "so_ngay": int(d.get("so_ngay") or 14),
        "lich_tuan": week,
        "tho": [{"id": t.get("id"), "ten": t.get("ten") or "", "chucDanh": t.get("chuc_danh") or "",
                 "moTa": t.get("mo_ta") or "", "anh": t.get("anh") or "", "tags": t.get("tags") or [],
                 "lam": t.get("lam"),
                 "ngayNghi": sorted(set((t.get("ngay_nghi") or []) + closed
                                        + [int(k) for k, v in (t.get("ca") or {}).items() if v == "nghi"]))}
                for t in d.get("tho") or [] if not t.get("an")],
        "dich_vu": [{"id": x.get("id"), "ten": x.get("ten") or "", "phut": int(x.get("phut") or 60),
                     "gia": x.get("gia") or ""} for x in d.get("dich_vu") or [] if not x.get("an")],
        "anh": {k: [{"url": x["url"], "loai": x.get("loai") or "anh"} for x in pics if x.get("vi_tri") == k]
                for k in ("bia", "gioi_thieu", "thu_vien")},
    }
    works = [x["url"] for x in _gallery(d) if not x.get("an") and _photo_ok(d, x.get("url"))]
    if works or _works_saved(d):
        out["mau_toc"] = works
    if isinstance(d.get("san_pham"), list):          # until the salon saves its products, the web keeps its own
        out["san_pham"] = [{"ten": x.get("ten") or "", "hang": x.get("hang") or "",
                            "anh": x.get("anh") if _photo_ok(d, x.get("anh")) else "",
                            "moTa": x.get("mo_ta") or "", "gia": x.get("gia") or ""}
                           for x in d["san_pham"] if not x.get("an")]
    return out


def _home_page(p: Path, slug: str = "") -> HTMLResponse:
    html = p.read_text(encoding="utf-8")
    # The web ships in 'demo' mode (made-up busy times). Here it switches to real data, pointed at its own api door.
    html = html.replace("CHE_DO: 'demo'", "CHE_DO: 'that'").replace("URL_API: ''", "URL_API: 'api'")
    d = _load(slug) if slug else None
    if d is not None:
        # What the salon edits in Hana (prices, hours, stylists, pictures) reaches the web here, before its script.
        data = json.dumps(_web_config(d), ensure_ascii=False).replace("</", "<\\/")
        tag = f"<script>window.HANA_SALON={data};</script>\n"
        i = html.find("<script>")
        html = html[:i] + tag + html[i:] if i >= 0 else html.replace("</body>", tag + "</body>")
    return HTMLResponse(html, headers={"Cache-Control": "no-cache"})


async def _public_api(request: Request, slug: str):
    d = _load(slug)
    if d is None:
        return JSONResponse({"ok": False, "lyDo": "Không tìm thấy salon."}, status_code=404)
    if request.method == "GET":
        q = request.query_params
        if q.get("hanh_dong") == "lich_ban_nhieu":
            # Every visible stylist over several days in ONE request (2026-12-16): the booking panel asked one
            # stylist-day at a time, ~70 round trips for "any stylist" over 14 days. Busy times only, as below.
            start = q.get("tu", "")
            try:
                first = date.fromisoformat(start) if _DATE_RE.match(start) else None
                days = max(1, min(int(q.get("so_ngay") or 14), 31))
            except ValueError:
                first = None
            if first is None:
                return JSONResponse({"ok": False}, status_code=400)
            out: Dict[str, Dict[str, list]] = {}
            for t in d.get("tho") or []:
                if t.get("an") or not t.get("id"):
                    continue
                per_day = {}
                for i in range(days):
                    day = (first + timedelta(days=i)).isoformat()
                    try:
                        ranges = sorted(_blocked(d, t["id"], day))
                    except ValueError:
                        ranges = []
                    per_day[day] = [{"bd": _hhmm(a), "kt": _hhmm(b)} for a, b in ranges]
                out[t["id"]] = per_day
            return {"ban": out}
        if q.get("hanh_dong") != "lich_ban":
            return JSONResponse({"ok": False}, status_code=400)
        stylist, day = q.get("tho", ""), q.get("ngay", "")
        if not _stylist(d, stylist) or not _DATE_RE.match(day):
            return {"ban": []}
        try:
            ranges = sorted(_blocked(d, stylist, day))
        except ValueError:
            ranges = []
        return {"ban": [{"bd": _hhmm(a), "kt": _hhmm(b)} for a, b in ranges]}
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
    if rel.startswith("media/"):
        m = _media_file(slug, rel[len("media/"):])
        if m is None:
            return Response(status_code=404)
        return FileResponse(m, headers={"Cache-Control": "public, max-age=604800", "X-Content-Type-Options": "nosniff"})
    if rel.rstrip("/") == "datlich":
        rel = ""                              # ngoctranhair.vn/datlich: the web opens its booking page by itself
    p = _site_file(slug, rel)
    if p is None:
        return HTMLResponse("<h3>Không tìm thấy trang.</h3>", status_code=404)
    if p.name == "index.html":
        return _home_page(p, slug)
    return FileResponse(p, headers={"Cache-Control": "public, max-age=86400"})


# ---------------------------------------------------------------- owner pages (owner session)
def _public_settings(d: dict) -> dict:
    return {k: d.get(k) for k in ("slug", "ten", "domains", "mo_cua", "dong_cua", "buoc", "so_ngay", "giong",
                                  "cho_google", "tho", "dich_vu", "gio_giua")}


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


async def _json_body_big(request: Request, cap: int = 4 << 20) -> dict:
    """Like _json_body with a larger cap (a customer list import: up to 5000 rows)."""
    try:
        raw = await request.body()
        if len(raw) > cap:
            return {}
        body = json.loads(raw.decode("utf-8") or "{}")
    except Exception:  # noqa: BLE001
        return {}
    return body if isinstance(body, dict) else {}


async def _json_body(request: Request) -> dict:
    """The JSON object of a salon page request; anything over 512 KB or not an object reads as {}."""
    try:
        raw = await request.body()
        if len(raw) > 512 * 1024:
            return {}
        body = json.loads(raw.decode("utf-8") or "{}")
    except Exception:  # noqa: BLE001
        return {}
    return body if isinstance(body, dict) else {}


def _no_salon():
    return JSONResponse({"error": "Không tìm thấy salon."}, status_code=404)


# ---------------------------------------------------------------- salon accounts (2026-12-04)
def _refused(request: Request, slug: str) -> Optional[JSONResponse]:
    """None when this request may work on this salon's book, otherwise the 403 to return.

    _auth_guard already let the request in: owner session, owner API token, or a staff cookie whose account is tied to
    the salon named in the path (staff_accounts.path_allowed). This repeats the salon check where the data is, so a
    future route outside that prefix can never hand one salon's book to another salon's account."""
    if _DEPS is None or _DEPS.staff_of is None:
        return None
    if _DEPS.owner_ok is not None and _DEPS.owner_ok(request):
        return None
    st = _DEPS.staff_of(request)
    if st is None or staff_accounts.clean_salon(st.get("salon")) == slug:
        return None
    return JSONResponse({"error": "Tài khoản này không mở được salon này."}, status_code=403)


def _actor(request: Request) -> str:
    st = _DEPS.staff_of(request) if _DEPS is not None and _DEPS.staff_of is not None else None
    if st is None or (_DEPS.owner_ok is not None and _DEPS.owner_ok(request)):
        return "Chủ Hana"
    return str(st.get("name") or st.get("user") or "Salon")


_MEDIA_TYPES = {"image/jpeg": ("jpg", "anh", 6 << 20), "image/png": ("png", "anh", 6 << 20),
                "image/webp": ("webp", "anh", 6 << 20), "video/mp4": ("mp4", "video", 80 << 20)}
# First bytes of each accepted file kind: the browser's content-type is only a claim.
_MEDIA_MAGIC = {"jpg": lambda h: h[:3] == b"\xff\xd8\xff", "png": lambda h: h[:8] == b"\x89PNG\r\n\x1a\n",
                "webp": lambda h: h[:4] == b"RIFF" and h[8:12] == b"WEBP", "mp4": lambda h: h[4:8] == b"ftyp"}
_MEDIA_NAME = re.compile(r"^[a-f0-9]{12}\.(jpg|png|webp|mp4)$")
# bai_dang: photos for Page posts, never on the web. chan_dung / san_pham: a stylist's or a product's own photo.
_POSITIONS = ("bia", "gioi_thieu", "thu_vien", "bai_dang", "chan_dung", "san_pham")
MAX_MEDIA = 120


def _media_dir(slug: str) -> Path:
    return _dir() / "media" / slug


def _media_file(slug: str, name: str) -> Optional[Path]:
    if not _MEDIA_NAME.match(name or ""):
        return None
    p = _media_dir(slug) / name
    return p if p.is_file() else None


def _admin_web(d: dict) -> dict:
    """Everything the Web salon page edits (no bookings)."""
    return {"ten": d.get("ten") or "", "hotline": d.get("hotline") or "", "dia_chi": d.get("dia_chi") or "",
            "zalo": d.get("zalo") or "", "facebook": d.get("facebook") or "",
            "khuyen_mai": {"chu": (d.get("khuyen_mai") or {}).get("chu") or "",
                           "hien": bool((d.get("khuyen_mai") or {}).get("hien"))},
            "lich_tuan": _week(d), "gio_giua": d.get("gio_giua") or "14:00",
            "tho": [{"id": t.get("id"), "ten": t.get("ten") or "", "chuc_danh": t.get("chuc_danh") or "",
                     "anh": t.get("anh") or "", "ngay_nghi": t.get("ngay_nghi") or [],
                     "ca": t.get("ca") or {}, "an": bool(t.get("an"))} for t in d.get("tho") or []],
            "dich_vu": [{"id": x.get("id"), "ten": x.get("ten") or "", "phut": int(x.get("phut") or 60),
                         "gia": x.get("gia") or "", "an": bool(x.get("an"))} for x in d.get("dich_vu") or []],
            "nghi_dot_xuat": sorted(d.get("nghi_dot_xuat") or [], key=lambda x: x.get("ngay") or ""),
            "anh": d.get("anh") or [], "cho_google": bool(d.get("cho_google")),
            "mau_toc": _gallery(d), "co_mau_toc": _has_section(d, "mau_toc"),
            "san_pham": [{"ten": x.get("ten") or "", "hang": x.get("hang") or "", "anh": x.get("anh") or "",
                          "mo_ta": x.get("mo_ta") or "", "gia": x.get("gia") or "", "an": bool(x.get("an"))}
                         for x in _products(d)],
            "co_san_pham": _has_section(d, "san_pham"),
            "domains": d.get("domains") or [], "slug": d.get("slug"), "phien": int(d.get("web_phien") or 0)}


_ID_RE = re.compile(r"^[a-z0-9_-]{1,30}$")


def _slug_id(name: str, taken: set) -> str:
    import unicodedata
    base = unicodedata.normalize("NFD", str(name or "")).encode("ascii", "ignore").decode().lower()
    base = re.sub(r"[^a-z0-9]+", "", base.replace("đ", "d"))[:20] or "x"
    out, n = base, 2
    while out in taken:
        out, n = f"{base}{n}", n + 1
    return out


def _apply_web(d: dict, body: dict) -> str:
    """Apply one save of the Web salon page. Only the sections present in `body` change. "" or the reason it failed."""
    if "thong_tin" in body:
        x = body["thong_tin"] if isinstance(body["thong_tin"], dict) else {}
        phone = re.sub(r"[^\d+ ]", "", str(x.get("hotline") or ""))[:16].strip()
        d["hotline"] = phone
        d["dia_chi"] = _clean(x.get("dia_chi"), 160)
        for k in ("zalo", "facebook"):
            if x.get(k) and not _https(x.get(k)):
                return "Link Zalo / Fanpage phải bắt đầu bằng https://"
            d[k] = _https(x.get(k))
        promo = x.get("khuyen_mai") if isinstance(x.get("khuyen_mai"), dict) else {}
        d["khuyen_mai"] = {"chu": _clean(promo.get("chu"), 160), "hien": bool(promo.get("hien"))}
    if "lich_tuan" in body:
        week = body["lich_tuan"]
        if not isinstance(week, list) or len(week) != 7:
            return "Giờ làm cần đủ 7 ngày."
        clean = []
        for w in week:
            w = w if isinstance(w, dict) else {}
            opens, closes = str(w.get("mo") or ""), str(w.get("dong") or "")
            if not w.get("nghi") and (not _TIME_RE.match(opens) or not _TIME_RE.match(closes)
                                      or _minutes(closes) <= _minutes(opens)):
                return "Giờ mở cửa phải sớm hơn giờ đóng cửa."
            clean.append({"nghi": bool(w.get("nghi")), "mo": opens if _TIME_RE.match(opens) else "09:00",
                          "dong": closes if _TIME_RE.match(closes) else "20:00"})
        if all(w["nghi"] for w in clean):
            return "Salon phải mở ít nhất một ngày trong tuần."
        d["lich_tuan"] = clean
        lo, hi = _outer_hours(d)
        d["mo_cua"], d["dong_cua"] = _hhmm(lo), _hhmm(hi)
        if _TIME_RE.match(str(body.get("gio_giua") or "")):
            d["gio_giua"] = body["gio_giua"]
    if "tho" in body:
        items = body["tho"] if isinstance(body["tho"], list) else None
        if not items:
            return "Cần ít nhất một thợ."
        old = {t.get("id"): t for t in d.get("tho") or []}
        out, taken = [], set()
        for x in items[:40]:
            if not isinstance(x, dict) or not _clean(x.get("ten"), 60):
                return "Mỗi thợ cần có tên."
            tid = str(x.get("id") or "")
            if tid not in old or tid in taken:
                tid = _slug_id(x.get("ten"), taken | set(old))
            taken.add(tid)
            t = dict(old.get(tid) or {"id": tid})
            t["ten"] = _clean(x.get("ten"), 60)
            t["chuc_danh"] = _clean(x.get("chuc_danh"), 80)
            photo = str(x.get("anh") or "")
            uploaded = {x.get("url") for x in d.get("anh") or []}
            t["anh"] = photo if (not photo or re.match(r"^images/[\w.-]+$", photo)
                                 or (re.match(r"^media/[a-f0-9]{12}\.(jpg|png|webp)$", photo) and photo in uploaded)) else ""
            t["ngay_nghi"] = sorted({int(v) for v in (x.get("ngay_nghi") or []) if str(v).isdigit() and 0 <= int(v) <= 6})
            ca = x.get("ca") if isinstance(x.get("ca"), dict) else {}
            t["ca"] = {}
            for k, v in ca.items():
                if str(k) not in ("0", "1", "2", "3", "4", "5", "6"):
                    continue
                if v in ("sang", "chieu", "nghi"):
                    t["ca"][str(k)] = v
                elif isinstance(v, dict):
                    err = _custom_shift(v)
                    if isinstance(err, str):
                        return f"{t['ten']}: {err}"
                    t["ca"][str(k)] = err
            t["an"] = bool(x.get("an"))
            out.append(t)
        d["tho"] = out
    if "dich_vu" in body:
        items = body["dich_vu"] if isinstance(body["dich_vu"], list) else None
        if not items:
            return "Cần ít nhất một dịch vụ."
        old = {x.get("id"): x for x in d.get("dich_vu") or []}
        out, taken = [], set()
        for x in items[:60]:
            if not isinstance(x, dict) or not _clean(x.get("ten"), 80):
                return "Mỗi dịch vụ cần có tên."
            try:
                minutes = int(x.get("phut") or 0)
            except (TypeError, ValueError):
                minutes = 0
            if not 10 <= minutes <= 600:
                return f"Thời gian làm của \"{_clean(x.get('ten'), 40)}\" phải từ 10 đến 600 phút."
            sid = str(x.get("id") or "")
            if sid not in old or sid in taken:
                sid = _slug_id(x.get("ten"), taken | set(old))
            taken.add(sid)
            item = dict(old.get(sid) or {"id": sid})
            item.update({"ten": _clean(x.get("ten"), 80), "phut": minutes, "gia": _clean(x.get("gia"), 40),
                         "an": bool(x.get("an"))})
            out.append(item)
        d["dich_vu"] = out
    if "nghi_dot_xuat" in body:
        items = body["nghi_dot_xuat"] if isinstance(body["nghi_dot_xuat"], list) else []
        ids = {t.get("id") for t in d.get("tho") or []}
        today = _now().date().isoformat()
        out = []
        for x in items[:200]:
            if not isinstance(x, dict) or not _DATE_RE.match(str(x.get("ngay") or "")):
                return "Ngày nghỉ không hợp lệ."
            who = str(x.get("tho") or "")
            if who and who not in ids:
                return "Không tìm thấy thợ của ngày nghỉ."
            if x["ngay"] < today:
                continue                      # past days off are dropped, the list stays short
            oid = str(x.get("id") or "")
            item = {"id": oid if _ID_RE.match(oid) else secrets.token_hex(4), "ngay": x["ngay"], "tho": who,
                    "ly_do": _clean(x.get("ly_do"), 120)}
            if x.get("tu") or x.get("den"):
                if not _partial(x):
                    return "Giờ bận: giờ bắt đầu phải sớm hơn giờ kết thúc."
                item.update({"tu": x["tu"], "den": x["den"]})
            out.append(item)
        d["nghi_dot_xuat"] = out
    if "mau_toc" in body:
        items = body["mau_toc"] if isinstance(body["mau_toc"], list) else []
        out, seen = [], set()
        for x in items[:40]:
            url = str(x.get("url") or "") if isinstance(x, dict) else ""
            if url in seen or not _photo_ok(d, url):
                continue                      # only the web's own pictures and the salon's uploads
            seen.add(url)
            out.append({"url": url, "an": bool(x.get("an"))})
        d["mau_toc"] = out
    if "san_pham" in body:
        items = body["san_pham"] if isinstance(body["san_pham"], list) else []
        out = []
        for x in items[:30]:
            if not isinstance(x, dict) or not _clean(x.get("ten"), 80):
                return "Mỗi sản phẩm cần có tên."
            photo = str(x.get("anh") or "")
            out.append({"ten": _clean(x.get("ten"), 80), "hang": _clean(x.get("hang"), 40),
                        "mo_ta": _clean(x.get("mo_ta"), 300), "gia": _clean(x.get("gia"), 40),
                        "anh": photo if _photo_ok(d, photo) else "", "an": bool(x.get("an"))})
        d["san_pham"] = out
    if "anh" in body:
        items = body["anh"][:MAX_MEDIA * 2] if isinstance(body["anh"], list) else []
        old = {x.get("id"): x for x in d.get("anh") or []}
        out = []
        for x in items:
            if not isinstance(x, dict) or x.get("id") not in old:
                continue                      # only re-order / hide / move pictures that were uploaded
            item = dict(old[x["id"]])
            if x.get("vi_tri") in _POSITIONS:
                item["vi_tri"] = x["vi_tri"]
            item["an"] = bool(x.get("an"))
            out.append(item)
        kept = {x["id"] for x in out}
        out += [x for x in d.get("anh") or [] if x.get("id") not in kept]   # a picture left out is not deleted here
        d["anh"] = out
    return ""


def _custom_shift(v: dict):
    """A custom shift {tu, den[, nghi_tu, nghi_den]} cleaned, or the reason it is wrong (a sentence)."""
    begin, finish = str(v.get("tu") or ""), str(v.get("den") or "")
    if not _TIME_RE.match(begin) or not _TIME_RE.match(finish) or finish <= begin:
        return "giờ bắt đầu ca phải sớm hơn giờ kết thúc."
    out = {"tu": begin, "den": finish}
    a, b = str(v.get("nghi_tu") or ""), str(v.get("nghi_den") or "")
    if a or b:
        if not _TIME_RE.match(a) or not _TIME_RE.match(b) or b <= a or a < begin or b > finish:
            return "giờ nghỉ giữa ca phải nằm trong ca và giờ bắt đầu sớm hơn giờ kết thúc."
        out.update({"nghi_tu": a, "nghi_den": b})
    return out


def _affected(d: dict) -> List[dict]:
    """Upcoming bookings that now fall on a day off or outside the stylist's hours: reception must call them."""
    now = _now()
    today, clock = now.date().isoformat(), now.strftime("%H:%M")
    out = []
    for b in d.get("lich") or []:
        if b.get("ngay", "") < today or b.get("trang_thai") in FREEING_STATES + ("xong", "da_den"):
            continue
        if b.get("ngay") == today and str(b.get("gio") or "") < clock:
            continue                          # already started: nobody to call about it
        try:
            w = _day_window(d, b["ngay"], b["tho"])
        except (KeyError, ValueError):
            continue
        start = _minutes(b["gio"])
        end = start + int(b.get("phut") or 60)
        if w is None or start < w[0] or end > w[1] \
                or any(start < gb and end > ga for ga, gb in _gaps(d, b["ngay"], b["tho"])):
            st = _stylist(d, b["tho"]) or {}
            out.append({"id": b["id"], "ngay": b["ngay"], "gio": b["gio"], "ten": b.get("ten"), "sdt": b.get("sdt"),
                        "tho": st.get("ten") or b["tho"], "tho_id": b["tho"], "dich_vu": b.get("dich_vu")})
    return sorted(out, key=lambda x: (x["ngay"], x["gio"]))


def _today_board(d: dict) -> List[dict]:
    """Where every stylist stands right now, for reception's "Stylists today" strip: off today, not in yet, done for
    the day, busy (a break or a quick "busy" tap) until when, with a client until when, or free."""
    now = _now()
    today, m = now.date().isoformat(), now.hour * 60 + now.minute
    out = []
    for t in d.get("tho") or []:
        if t.get("an"):
            continue
        sid = t.get("id")
        w = _day_window(d, today, sid)
        row = {"id": sid, "ten": t.get("ten"), "khung": [_hhmm(w[0]), _hhmm(w[1])] if w else None,
               "nhanh": any(o.get("tho") == sid and o.get("ngay") == today
                            and (not _partial(o) or _minutes(o["den"]) > m) for o in d.get("ban_nhanh") or [])}
        gaps = sorted(_gaps(d, today, sid))
        jobs = sorted((_minutes(b["gio"]), _minutes(b["gio"]) + int(b.get("phut") or 60)) for b in d.get("lich") or []
                      if b.get("tho") == sid and b.get("ngay") == today
                      and b.get("trang_thai") not in FREEING_STATES + ("xong",))

        def until(ranges, at=None):
            at = m if at is None else at
            hit = next(((a, b) for a, b in ranges if a <= at < b), None)
            if not hit:
                return None
            end = hit[1]
            for a, b in ranges:               # back-to-back stretches read as one
                if a <= end < b:
                    end = b
            return end
        if w is None:
            row["trang_thai"] = "nghi"
        elif m < w[0]:
            g = until(gaps, w[0])               # busy from before the shift: say until when, not "starts at"
            if g is not None and g > w[0]:
                row.update(trang_thai="ban", den=_hhmm(min(g, w[1])))
            else:
                row.update(trang_thai="chua_vao", den=_hhmm(w[0]))
        elif m >= w[1]:
            row["trang_thai"] = "het_ca"
        elif (g := until(gaps)) is not None:
            row.update(trang_thai="ban", den=_hhmm(min(g, w[1])))
        elif (j := until(jobs)) is not None:
            row.update(trang_thai="co_khach", den=_hhmm(min(j, w[1])))
        else:
            row["trang_thai"] = "ranh"
        out.append(row)
    return out


def _quick_busy(d: dict, body: dict) -> str:
    """Reception's one-tap change for today: busy N minutes, busy until a time, off today, or free again."""
    sid = str(body.get("tho") or "")
    if not _stylist(d, sid):
        return "Không tìm thấy thợ này."
    now = _now()
    today, clock = now.date().isoformat(), now.strftime("%H:%M")
    items = [o for o in d.get("ban_nhanh") or [] if o.get("ngay", "") >= today]
    kind = body.get("kieu")
    if kind == "ranh":
        kept = []
        for o in items:
            if o.get("tho") != sid or o.get("ngay") != today:
                kept.append(o)
            elif _partial(o) and o["tu"] < clock < o["den"]:
                kept.append({**o, "den": clock})          # the part already spent stays, the rest is freed
            elif _partial(o) and o["den"] <= clock:
                kept.append(o)
        items = kept
    elif kind == "ca_ngay":
        items.append({"id": secrets.token_hex(4), "ngay": today, "tho": sid})
    elif kind in ("phut", "den"):
        if kind == "phut":
            try:
                minutes = int(body.get("phut") or 0)
            except (TypeError, ValueError):
                minutes = 0
            if not 5 <= minutes <= 720:
                return "Số phút bận không hợp lệ."
            end = _hhmm(min(now.hour * 60 + now.minute + minutes, 23 * 60 + 59))
            if end <= clock:
                return "Đã hết ngày, không báo bận thêm được."
        else:
            end = str(body.get("den") or "")
            if not _TIME_RE.match(end) or end <= clock:
                return "Giờ bận phải muộn hơn bây giờ."
        items.append({"id": secrets.token_hex(4), "ngay": today, "tho": sid, "tu": clock, "den": end})
    else:
        return "Yêu cầu không hợp lệ."
    d["ban_nhanh"] = items
    return ""


def _overview(d: dict) -> dict:
    now = _now()
    today = now.date().isoformat()
    week_ago = (now.date() - timedelta(days=6)).isoformat()
    month = today[:7]
    items = d.get("lich") or []
    live = [b for b in items if b.get("trang_thai") not in FREEING_STATES]
    todays = sorted([b for b in live if b.get("ngay") == today], key=lambda b: b.get("gio") or "")
    names = {t.get("id"): t.get("ten") for t in d.get("tho") or []}
    by_source: Dict[str, int] = {}
    for b in items:
        if week_ago <= time.strftime("%Y-%m-%d", time.localtime(b.get("tao_luc") or 0)) <= today:
            by_source[b.get("nguon") or "quay"] = by_source.get(b.get("nguon") or "quay", 0) + 1
    return {
        "hom_nay": len(todays),
        "da_den": sum(1 for b in todays if b.get("trang_thai") in ("da_den", "xong")),
        "con_lai": [{"id": b["id"], "gio": b["gio"], "ten": b.get("ten"), "dich_vu": b.get("dich_vu"),
                     "tho": names.get(b["tho"]) or b["tho"], "nguon": b.get("nguon"), "trang_thai": b.get("trang_thai")}
                    for b in todays if b.get("trang_thai") == "moi" and b["gio"] >= now.strftime("%H:%M")][:8],
        "chua_nghe": sum(1 for b in items if not b.get("da_nghe")),
        "tuan_theo_nguon": by_source,
        "thang": sum(1 for b in live if str(b.get("ngay") or "").startswith(month)),
        "khong_den_thang": sum(1 for b in items if b.get("trang_thai") == "khong_den"
                               and str(b.get("ngay") or "").startswith(month)),
        "sap_toi": sum(1 for b in live if b.get("ngay", "") > today and b.get("trang_thai") == "moi"),
        "bay_gio": now.strftime("%Y-%m-%d %H:%M"),
        "tho_hom_nay": _today_board(d),
    }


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
    def _list_salons(request: Request):
        return {"salon": [{"slug": s, "ten": (_load(s) or {}).get("ten") or s} for s in _slugs()
                          if _refused(request, s) is None]}

    @app.get("/salon/api/{slug}/lich")
    def _view(request: Request, slug: str, start: str = Query("", alias="tu"), end: str = Query("", alias="den")):
        if (r := _refused(request, slug)):
            return r
        d = _load(slug)
        if d is None:
            return _no_salon()
        start = start if _DATE_RE.match(start) else _now().date().isoformat()
        end = end if _DATE_RE.match(end) else start
        items = [b for b in d.get("lich") or [] if start <= b.get("ngay", "") <= end]
        unheard = [b for b in d.get("lich") or [] if not b.get("da_nghe")]
        # Each stylist's working window on the first day shown (shift, weekly or one-off day off), for the grid.
        windows, gaps = {}, {}
        for t in d.get("tho") or []:
            try:
                w = _day_window(d, start, t.get("id"))
            except ValueError:
                w = None
            windows[t.get("id")] = [_hhmm(w[0]), _hhmm(w[1])] if w else None
            try:
                gaps[t.get("id")] = [[_hhmm(a), _hhmm(b)] for a, b in sorted(_gaps(d, start, t.get("id")))] if w else []
            except ValueError:
                gaps[t.get("id")] = []
        return {"cai_dat": _public_settings(d), "lich": items, "chua_nghe": unheard, "khung": windows, "ban": gaps,
                "tho_hom_nay": _today_board(d),
                "bay_gio": _now().strftime("%Y-%m-%d %H:%M")}

    @app.post("/salon/api/{slug}/lich")
    async def _add(slug: str, request: Request):
        if (r := _refused(request, slug)):
            return r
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
        if (r := _refused(request, slug)):
            return r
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
    def _heard_all(request: Request, slug: str):
        if (r := _refused(request, slug)):
            return r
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
        if (r := _refused(request, slug)):
            return r
        body = await _json_body(request)
        with _LOCK:
            d = _load(slug)
            if d is None:
                return _no_salon()
            if body.get("giong") in VOICES:
                d["giong"] = body["giong"]
            # Showing the web to Google, and the raw opening hours, stay with Hana's owner (the salon page says so).
            # No salon-account cookie means the auth guard already let the owner (browser, token or no-login mode) in.
            owner = (deps.staff_of(request) if deps.staff_of else None) is None or bool(deps.owner_ok and deps.owner_ok(request))
            if isinstance(body.get("cho_google"), bool) and owner:
                d["cho_google"] = body["cho_google"]
                _HOST_CACHE["ts"] = 0.0
            for k in ("mo_cua", "dong_cua"):
                if owner and _TIME_RE.match(str(body.get(k) or "")):
                    d[k] = body[k]
            _save(slug, d)
        return {"ok": True, "cai_dat": _public_settings(d)}

    @app.get("/salon/api/{slug}/doc")
    async def _speak(request: Request, slug: str, text: str = "", voice: str = Query("", alias="giong")):
        """Spoken alert of a new booking for reception (Edge TTS, free), independent of Hana's own voice setting."""
        if (r := _refused(request, slug)):
            return r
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

    # ------------------------------------------------ salon account page (2026-12-04)
    @app.get("/salon")
    def _account_page():
        if deps.account_page is None or not deps.account_page.is_file():
            return HTMLResponse("<h3>Chưa có trang tài khoản salon.</h3>", status_code=404)
        return FileResponse(deps.account_page, headers={"Cache-Control": "no-store"})

    @app.get("/salon/me")
    def _me(request: Request, slug: str = Query("", alias="s")):
        st = deps.staff_of(request) if deps.staff_of else None
        owner = st is None or bool(deps.owner_ok and deps.owner_ok(request))
        if owner:
            all_slugs = _slugs()
            slug = slug if slug in all_slugs else (all_slugs[0] if all_slugs else "")
            salons = [{"slug": x, "ten": (_load(x) or {}).get("ten") or x} for x in all_slugs]
            name, perms = "Chủ Hana", list(staff_accounts.PERMS)
            sections = list(staff_accounts.SALON_SECTIONS)
        else:
            slug = staff_accounts.clean_salon(st.get("salon"))
            salons = [{"slug": slug, "ten": (_load(slug) or {}).get("ten") or slug}] if slug else []
            name, perms = str(st.get("name") or st.get("user") or ""), staff_accounts.perms_of(st)
            sections = staff_accounts.salon_sections(st)
        d = _load(slug) if slug else None
        if d is None:
            return JSONResponse({"error": "Tài khoản này chưa được gắn với salon nào.", "owner": owner},
                                status_code=404)
        return {"ok": True, "owner": owner, "slug": slug, "salons": salons, "name": name, "perms": perms, "muc": sections,
                "ten_salon": d.get("ten") or slug, "domains": d.get("domains") or [],
                "web": f"https://{(d.get('domains') or [''])[0]}/" if d.get("domains") else f"/w/{slug}/"}

    @app.get("/salon/api/{slug}/tong-quan")
    def _overview_route(request: Request, slug: str):
        if (r := _refused(request, slug)):
            return r
        d = _load(slug)
        return _no_salon() if d is None else {"ok": True, **_overview(d)}

    @app.post("/salon/api/{slug}/ban")
    async def _quick_busy_route(request: Request, slug: str):
        if (r := _refused(request, slug)):
            return r
        body = await _json_body(request)
        with _LOCK:
            d = _load(slug)
            if d is None:
                return _no_salon()
            before = {x["id"] for x in _affected(d)}
            err = _quick_busy(d, body)
            if err:
                return JSONResponse({"error": err}, status_code=400)
            _save(slug, d)
        sid = str(body.get("tho") or "")
        return {"ok": True, "tho_hom_nay": _today_board(d),
                "can_goi": [x for x in _affected(d) if x["id"] not in before and x["tho_id"] == sid]}

    @app.get("/salon/api/{slug}/web")
    def _web_get(request: Request, slug: str):
        if (r := _refused(request, slug)):
            return r
        d = _load(slug)
        return _no_salon() if d is None else {"ok": True, "web": _admin_web(d)}

    @app.post("/salon/api/{slug}/web")
    async def _web_save(request: Request, slug: str):
        if (r := _refused(request, slug)):
            return r
        body = await _json_body(request)
        with _LOCK:
            d = _load(slug)
            if d is None:
                return _no_salon()
            # Two devices editing at once: a page loaded before someone else's save must reload, not overwrite it.
            if "phien" in body and str(body.get("phien")) != str(int(d.get("web_phien") or 0)):
                return JSONResponse({"error": "Trang Web salon vừa được sửa ở máy khác. Bấm \"Bỏ thay đổi\" để tải bản mới rồi sửa lại.",
                                     "het_phien": True}, status_code=409)
            before = {x["id"] for x in _affected(d)}
            err = _apply_web(d, body)
            if err:
                return JSONResponse({"error": err}, status_code=400)
            d["web_sua_luc"] = int(time.time())
            d["web_sua_boi"] = _actor(request)
            d["web_phien"] = int(d.get("web_phien") or 0) + 1
            _save(slug, d)
        return {"ok": True, "web": _admin_web(d), "can_goi": [x for x in _affected(d) if x["id"] not in before]}

    @app.post("/salon/api/{slug}/anh")
    async def _media_upload(request: Request, slug: str, position: str = Query("thu_vien", alias="vi_tri")):
        """One picture (resized in the browser) or one short video, sent as the raw request body."""
        if (r := _refused(request, slug)):
            return r
        kind = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
        if kind not in _MEDIA_TYPES:
            return JSONResponse({"error": "Chỉ nhận ảnh JPG, PNG, WEBP hoặc video MP4."}, status_code=400)
        ext, media, cap = _MEDIA_TYPES[kind]
        too_big = JSONResponse({"error": "Video quá lớn (tối đa 80 MB, khoảng 1 phút). Video dài hãy đăng lên "
                                         "Page hoặc YouTube." if media == "video" else "Ảnh quá lớn."}, status_code=413)
        try:
            if int(request.headers.get("content-length") or 0) > cap:
                return too_big
        except ValueError:
            return JSONResponse({"error": "Yêu cầu không hợp lệ."}, status_code=400)
        d = _load(slug)
        if d is None:
            return _no_salon()
        if len(d.get("anh") or []) >= MAX_MEDIA:
            return JSONResponse({"error": f"Tối đa {MAX_MEDIA} ảnh/video. Xoá bớt ảnh cũ trước."}, status_code=400)
        folder = _media_dir(slug)
        folder.mkdir(parents=True, exist_ok=True)
        name = f"{secrets.token_hex(6)}.{ext}"
        tmp, size, kept = folder / (name + ".part"), 0, False
        try:
            with open(tmp, "wb") as f:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > cap:
                        return too_big
                    f.write(chunk)
            if size < 100:
                return JSONResponse({"error": "File trống."}, status_code=400)
            with open(tmp, "rb") as f:
                head = f.read(12)
            if not _MEDIA_MAGIC[ext](head):
                return JSONResponse({"error": "File không đúng là ảnh JPG/PNG/WEBP hoặc video MP4."}, status_code=400)
            item = {"id": name.split(".")[0], "url": f"media/{name}", "loai": media,
                    "vi_tri": position if position in _POSITIONS else "thu_vien", "an": False,
                    "luc": int(time.time()), "boi": _actor(request)}
            with _LOCK:
                d = _load(slug)
                if len(d.get("anh") or []) >= MAX_MEDIA:   # parallel uploads cannot pass the cap
                    return JSONResponse({"error": f"Tối đa {MAX_MEDIA} ảnh/video. Xoá bớt ảnh cũ trước."}, status_code=400)
                os.replace(tmp, folder / name)
                kept = True
                d.setdefault("anh", []).append(item)
                _save(slug, d)
            return {"ok": True, "anh": item}
        finally:
            if not kept:
                tmp.unlink(missing_ok=True)       # an aborted or refused upload leaves nothing on disk

    @app.post("/salon/api/{slug}/anh/{mid}/xoa")
    def _media_delete(request: Request, slug: str, mid: str):
        if (r := _refused(request, slug)):
            return r
        with _LOCK:
            d = _load(slug)
            if d is None:
                return _no_salon()
            item = next((x for x in d.get("anh") or [] if x.get("id") == mid), None)
            if item is None:
                return JSONResponse({"error": "Không tìm thấy ảnh."}, status_code=404)
            d["anh"] = [x for x in d["anh"] if x.get("id") != mid]
            for t in d.get("tho") or []:
                if t.get("anh") == item.get("url"):
                    t["anh"] = ""
            for x in d.get("san_pham") or []:
                if x.get("anh") == item.get("url"):
                    x["anh"] = ""
            if _works_saved(d):
                d["mau_toc"] = [x for x in _gallery(d) if x.get("url") != item.get("url")]
            _save(slug, d)
        f = _media_file(slug, str(item.get("url") or "").replace("media/", "", 1))
        if f is not None:
            f.unlink(missing_ok=True)
        return {"ok": True}

    import salon_care   # batch 2: customers, care, Zalo lists, Page posts, report (needs this module loaded)
    salon_care.register(app)
