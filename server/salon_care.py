"""Salon account, batch 2 (2026-12-05): customers, customer care, Zalo send lists, Page posts, report.

Everything here is read from the salon's own booking book (salon_booking.py, STATE_DIR/salon/<slug>.json):
- Customers: one card per phone number (a booking without a phone groups by name). Visits, last visit, usual service and
  stylist, an estimated spend from the price list, plus what the salon writes itself (note, birthday, labels).
- Customer care: every day the book makes its own to-do list (remind tomorrow's bookings, thank yesterday's guests,
  re-book a no-show, invite back after N days, birthday wishes). Each item carries a ready message; reception sends it
  in one tap (Zalo on the phone, or SMS) and the item leaves the list. Nothing is sent by Hana on its own: a personal
  Zalo that writes to many strangers gets locked by Zalo.
- Zalo send lists: one message to a group of customers ({ten} is filled per customer), worked through one by one.
- Page posts: text + photos to the salon's Facebook Page, now or scheduled. Which Page a salon may post to is picked by
  Hana's owner only (field "fanpage"); the salon account never sees any other Page of the owner.
- Report: bookings, arrivals, no-shows, estimated revenue, new vs returning customers, by source/stylist/service/day.

Same storage contract as salon_booking: field names in the JSON stay Vietnamese.
"""
from __future__ import annotations

import re
import secrets
import time
import unicodedata
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

import httpx
from fastapi import Query, Request
from fastapi.responses import JSONResponse

import salon_booking as sb

DONE = ("da_den", "xong")
CARE_KINDS = ("nhac_lich", "hoi_tham", "cam_on", "khong_den", "quay_lai", "sinh_nhat")
CARE_DEFAULT = {
    "nhac_lich": {"ten": "Nhắc lịch hẹn ngày mai", "bat": True,
                  "mau": "{salon} xin chào {ten}! Salon nhắc lịch {dich_vu} của mình lúc {gio} {ngay} với thợ {tho}. "
                         "Cần đổi giờ cứ nhắn salon nhé ạ."},
    # Owner 2026-12-08: N days after a visit, ask how the hair is doing; a perm and a colour get their own care tips.
    "hoi_tham": {"ten": "Hỏi thăm tóc sau khi làm", "bat": True, "so_ngay": 3,
                 "mau": "{salon} hỏi thăm {ten}: tóc {dich_vu} của mình {so_ngay} ngày nay về nhà ổn không ạ? Có gì "
                        "chưa ưng mình nhắn salon để được hỗ trợ nhé!",
                 "mau_uon": "{salon} hỏi thăm {ten}: tóc uốn của mình {so_ngay} ngày nay vào nếp đẹp không ạ? Mấy tuần "
                            "đầu mình dùng dầu gội cho tóc uốn, thoa kem dưỡng và bóp lọn khi sấy để sóng giữ lâu nhé. "
                            "Có gì chưa ưng cứ nhắn salon ạ!",
                 "mau_nhuom": "{salon} hỏi thăm {ten}: màu tóc của mình {so_ngay} ngày nay lên ưng không ạ? Mình nhớ "
                              "dùng dầu gội giữ màu, gội nước mát và hạn chế nắng gắt để màu bền lâu nhé. Có gì chưa "
                              "ưng cứ nhắn salon ạ!"},
    "cam_on": {"ten": "Cảm ơn khách hôm qua", "bat": True,
               "mau": "{salon} cảm ơn {ten} đã ghé làm {dich_vu} hôm qua ạ. Tóc về nhà có gì chưa ưng, mình nhắn "
                      "salon để được hỗ trợ nhé!"},
    "khong_den": {"ten": "Hẹn lại khách không đến", "bat": True,
                  "mau": "{salon} chào {ten}, mình có lịch {dich_vu} lúc {gio} {ngay} mà chưa ghé được. Mình muốn hẹn "
                         "giờ khác không ạ? Đặt nhanh tại {web}"},
    "quay_lai": {"ten": "Mời khách lâu chưa quay lại", "bat": True, "so_ngay": 45,
                 "mau": "Lâu rồi {salon} chưa gặp {ten}! Lần trước mình làm {dich_vu} cách đây {so_ngay} ngày, tóc "
                        "chắc đến lúc chăm lại rồi ạ. Đặt lịch tại {web} hoặc nhắn salon nhé."},
    "sinh_nhat": {"ten": "Chúc mừng sinh nhật", "bat": True,
                  "mau": "{salon} chúc mừng sinh nhật {ten}! Chúc mình luôn xinh đẹp, vui vẻ. Tháng sinh nhật ghé "
                         "salon nhé ạ!"},
}
GROUPS = ("tat_ca", "quen", "moi", "khach_cu", "lau_chua_quay", "hay_bo_hen", "sinh_nhat_thang")
MAX_CARE_LIST = 60
MAX_SEND_LISTS = 30
MAX_RECIPIENTS = 500
MAX_POSTS = 300
MAX_POST_PHOTOS = 10
_KEY_RE = re.compile(r"^(0\d{9}|ten:[^\x00-\x1f<>\"'`]{1,60})$")
_BDAY_RE = re.compile(r"^(0?[1-9]|[12]\d|3[01])/(0?[1-9]|1[0-2])$")


# ---------------------------------------------------------------- helpers
def _today() -> date:
    return sb._now().date()


def _phone(v: Any) -> str:
    digits = re.sub(r"\D", "", str(v or ""))
    if digits.startswith("84") and len(digits) == 11:
        digits = "0" + digits[2:]
    return digits if sb._PHONE_RE.match(digits) else ""


def _name_key(name: Any) -> str:
    return " ".join(str(name or "").lower().split())[:60]


def _plain_vi(text: Any) -> str:
    """Lower case without Vietnamese marks: "Uốn + Nhuộm" -> "uon + nhuom"."""
    t = unicodedata.normalize("NFD", str(text or "").lower().replace("đ", "d"))
    return "".join(ch for ch in t if unicodedata.category(ch) != "Mn")


def _key(b: dict) -> str:
    p = _phone(b.get("sdt"))
    if p:
        return p
    n = _name_key(sb._clean(b.get("ten"), 60))
    return f"ten:{n}" if n else ""


def price(text: Any) -> int:
    """Rough VND amount of a price written by hand: "350k", "350.000đ", "Từ 1tr2", "1,5 triệu", "500"."""
    t = unicodedata.normalize("NFC", str(text or "")).lower().replace(" ", "")
    m = re.search(r"(\d+(?:[.,]\d+)*)(k|tr|triệu|trieu|nghìn|ngàn|ngan)?(\d{1,3})?", t)
    if not m:
        return 0
    num, unit, tail = m.group(1), m.group(2) or "", m.group(3) or ""
    if re.fullmatch(r"\d{1,3}([.,]\d{3})+", num):
        val = float(re.sub(r"[.,]", "", num))
    else:
        try:
            val = float(num.replace(",", "."))
        except ValueError:
            return 0
    if unit in ("k", "nghìn", "ngàn", "ngan"):
        val *= 1000
    elif unit in ("tr", "triệu", "trieu"):
        val = val * 1_000_000 + (int(tail) * 10 ** (6 - len(tail)) if tail else 0)
    elif val < 5000:
        val *= 1000
    return int(val)


def _prices(d: dict) -> Dict[str, int]:
    return {_name_key(x.get("ten")): price(x.get("gia")) for x in d.get("dich_vu") or []}


def _stylists(d: dict) -> Dict[str, str]:
    return {t.get("id"): t.get("ten") or t.get("id") for t in d.get("tho") or []}


def _came(b: dict, today: str) -> bool:
    """A visit: marked arrived/done, or a past booking nobody marked as no-show or cancelled."""
    st = b.get("trang_thai")
    return st in DONE or (st == "moi" and str(b.get("ngay") or "") < today)


def _web(d: dict) -> str:
    doms = d.get("domains") or []
    return doms[0] if doms else ""


def _day_text(day: str, today: date) -> str:
    try:
        when = date.fromisoformat(day)
    except ValueError:
        return day
    diff = (when - today).days
    if diff == 0:
        return "hôm nay"
    if diff == 1:
        return "ngày mai"
    if diff == -1:
        return "hôm qua"
    return f"{sb._weekday_name(day)} {when.day}/{when.month}"


def _fill(tpl: str, values: Dict[str, Any]) -> str:
    return re.sub(r"\{(\w+)\}", lambda m: str(values.get(m.group(1), m.group(0))), tpl or "").strip()


def _profiles(d: dict) -> Dict[str, dict]:
    p = d.get("khach_ho_so")
    return p if isinstance(p, dict) else {}


# ---------------------------------------------------------------- import (the salon's own customer list)
MAX_IMPORT = 5000


def birthday(v: Any) -> Tuple[Optional[str], int]:
    """("d/m", year or 0) from "21/7", "21/07/1990", "1990-07-21", an Excel day number; ("", 0) when empty; (None, 0)
    when it cannot be a date."""
    t = str(v if v is not None else "").strip()
    if not t:
        return "", 0
    when = parse_date(t)
    if when:
        return f"{when.day}/{when.month}", when.year if when.year > 1900 else 0
    m = re.fullmatch(r"(\d{1,2})[/.\-](\d{1,2})", t)
    if m and 1 <= int(m.group(1)) <= 31 and 1 <= int(m.group(2)) <= 12:
        return f"{int(m.group(1))}/{int(m.group(2))}", 0
    return None, 0


def parse_date(v: Any) -> Optional[date]:
    """A date written by hand or by Excel: 21/7/2025, 21-07-25, 2025-07-21, 21.7.2025, or an Excel day number."""
    t = str(v if v is not None else "").strip()
    if not t:
        return None
    if re.fullmatch(r"\d{4,5}(\.0+)?", t):                      # Excel stores dates as days since 1899-12-30
        n = int(float(t))
        if 3000 <= n <= 80000:
            return date(1899, 12, 30) + timedelta(days=n)
        return None
    m = re.fullmatch(r"(\d{4})[/.\-](\d{1,2})[/.\-](\d{1,2})(?:[ T].*)?", t)
    if m:
        y, mo, dd = int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        m = re.fullmatch(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2}|\d{4})(?:[ T].*)?", t)
        if not m:
            return None
        dd, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if y < 100:
            y += 2000 if y <= (_today().year % 100) else 1900
    try:
        return date(y, mo, dd)
    except ValueError:
        return None


def import_phone(v: Any) -> str:
    """Like _phone, and also mends what Excel does to numbers: the leading 0 dropped, "9.12E+08", "912345678.0"."""
    t = str(v if v is not None else "").strip()
    if re.fullmatch(r"\d+\.0+", t):
        t = t.split(".")[0]
    if re.fullmatch(r"\d(\.\d+)?[eE]\+\d+", t):
        t = str(int(float(t)))
    digits = re.sub(r"\D", "", t)
    if len(digits) == 9 and digits[0] in "35789":
        digits = "0" + digits
    return _phone(digits)


def import_rows(d: dict, rows: List[dict], save: bool) -> dict:
    """Check (and with save=True store) imported customers. Each row: ten, sdt, ngay_sinh, lan_cuoi (+ optional
    dich_vu, ghi_chu). A phone already known merges into that customer; nothing a salon typed before is erased."""
    profiles = dict(_profiles(d))
    known = {_key(b) for b in d.get("lich") or []} | set(profiles)
    today = _today()
    errors, seen = [], {}
    added = updated = 0
    for i, r in enumerate(rows[:MAX_IMPORT], start=1):
        if not isinstance(r, dict):
            continue
        name = sb._clean(r.get("ten"), 60)
        phone = import_phone(r.get("sdt"))
        if not name and not phone and not r.get("ngay_sinh") and not r.get("lan_cuoi"):
            continue                                          # empty line
        if not phone:
            errors.append({"dong": i, "ly_do": f"Số điện thoại không hợp lệ: {str(r.get('sdt') or '(trống)')[:20]}"})
            continue
        bd, year = birthday(r.get("ngay_sinh"))
        if bd is None:
            errors.append({"dong": i, "ly_do": f"Ngày sinh không đọc được: {str(r.get('ngay_sinh'))[:20]}"})
            continue
        last = parse_date(r.get("lan_cuoi")) if str(r.get("lan_cuoi") or "").strip() else None
        if str(r.get("lan_cuoi") or "").strip() and (last is None or last > today):
            errors.append({"dong": i, "ly_do": f"Ngày đến gần nhất không đọc được: {str(r.get('lan_cuoi'))[:20]}"})
            continue
        if phone in seen:
            errors.append({"dong": i, "ly_do": f"Trùng số với dòng {seen[phone]} (giữ dòng đầu)"})
            continue
        seen[phone] = i
        prof = dict(profiles.get(phone) or {})
        if phone in known:
            updated += 1
        else:
            added += 1
        prof["nhap"] = True
        if name:
            prof["ten"] = name
        if bd:
            prof["sinh_nhat"], prof["nam_sinh"] = bd, year
        if last:
            prof["lan_cuoi_nhap"] = max(prof.get("lan_cuoi_nhap") or "", last.isoformat())
        if sb._clean(r.get("dich_vu"), 80):
            prof["dich_vu"] = sb._clean(r.get("dich_vu"), 80)
        if sb._clean(r.get("ghi_chu"), 500) and not prof.get("ghi_chu"):
            prof["ghi_chu"] = sb._clean(r.get("ghi_chu"), 500)
        profiles[phone] = prof
    if save:
        d["khach_ho_so"] = profiles
    return {"moi": added, "cap_nhat": updated, "loi": errors[:200], "so_loi": len(errors),
            "qua_nhieu": len(rows) > MAX_IMPORT}


def read_sheet(raw: bytes, kind: str) -> List[List[str]]:
    """The first sheet of an .xlsx, or a CSV/TSV text, as rows of cell text. No third-party library: an .xlsx is a zip
    of XML files (shared strings + sheet1)."""
    if kind == "xlsx":
        import io
        import zipfile
        import xml.etree.ElementTree as ET
        ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            names = z.namelist()
            shared = []
            if "xl/sharedStrings.xml" in names:
                for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", ns):
                    shared.append("".join(t.text or "" for t in si.iter("{%s}t" % ns["m"])))
            sheet = "xl/worksheets/sheet1.xml" if "xl/worksheets/sheet1.xml" in names else \
                next((n for n in sorted(names) if n.startswith("xl/worksheets/sheet")), "")
            if not sheet:
                return []
            out = []
            for row in ET.fromstring(z.read(sheet)).iter("{%s}row" % ns["m"]):
                cells = {}
                for c in row.findall("m:c", ns):
                    ref = re.match(r"([A-Z]+)", c.get("r") or "")
                    col = 0
                    for ch in (ref.group(1) if ref else ""):
                        col = col * 26 + ord(ch) - 64
                    v = c.find("m:v", ns)
                    if c.get("t") == "s" and v is not None:
                        text = shared[int(v.text)] if v.text and int(v.text) < len(shared) else ""
                    elif c.get("t") == "inlineStr":
                        text = "".join(t.text or "" for t in c.iter("{%s}t" % ns["m"]))
                    else:
                        text = v.text if v is not None and v.text else ""
                    cells[(col or len(cells) + 1) - 1] = text
                if cells:
                    out.append([cells.get(i, "") for i in range(max(cells) + 1)])
                if len(out) > MAX_IMPORT + 1:
                    break
            return out
    text = raw.decode("utf-8-sig", errors="replace")
    import csv
    import io
    lines = text.splitlines()
    delim = "\t" if lines and "\t" in lines[0] else (";" if lines and lines[0].count(";") > lines[0].count(",") else ",")
    return [row for row in csv.reader(io.StringIO(text), delimiter=delim)][:MAX_IMPORT + 1]


# ---------------------------------------------------------------- customers
def customers(d: dict) -> List[dict]:
    """One card per customer: everyone with a booking, plus everyone the salon imported from its own list."""
    today = _today()
    ts = today.isoformat()
    prices, names = _prices(d), _stylists(d)
    back_after = int(_care_settings(d)["quay_lai"].get("so_ngay") or 45)
    groups: Dict[str, List[dict]] = {}
    for b in d.get("lich") or []:
        k = _key(b)
        if k:
            groups.setdefault(k, []).append(b)
    profiles = _profiles(d)
    for k, prof in profiles.items():
        if prof.get("nhap") and k not in groups:
            groups[k] = []                      # imported customer who never booked through Hana
    out = []
    for k, items in groups.items():
        items.sort(key=lambda b: (b.get("ngay") or "", b.get("gio") or ""))
        prof = profiles.get(k) or {}
        visits = [b for b in items if _came(b, ts)]
        future = [b for b in items if b.get("trang_thai") == "moi" and str(b.get("ngay") or "") >= ts]
        svc: Dict[str, int] = {}
        sty: Dict[str, int] = {}
        for b in visits or items:
            svc[b.get("dich_vu") or ""] = svc.get(b.get("dich_vu") or "", 0) + 1
            sty[b.get("tho") or ""] = sty.get(b.get("tho") or "", 0) + 1
        imported_last = prof.get("lan_cuoi_nhap") or ""
        last = max(visits[-1]["ngay"] if visits else "", imported_last)
        days = (today - date.fromisoformat(last)).days if last else None
        no_show = sum(1 for b in items if b.get("trang_thai") == "khong_den")
        tags = []
        if len(visits) >= 3:
            tags.append("quen")
        elif len(visits) <= 1 and not prof.get("nhap"):
            tags.append("moi")
        if prof.get("nhap"):
            tags.append("khach_cu")
        if days is not None and days >= back_after and not future:
            tags.append("lau_chua_quay")
        if no_show >= 2:
            tags.append("hay_bo_hen")
        first = (visits or items)[0].get("ngay") if (visits or items) else ""
        out.append({
            "key": k, "ten": prof.get("ten") or (items[-1].get("ten") if items else "") or "",
            "sdt": _phone(items[-1].get("sdt")) if items else _phone(k),
            "lan_den": len(visits), "lan_dat": sum(1 for b in items if b.get("trang_thai") != "huy"),
            "khong_den": no_show, "lan_dau": min(x for x in (first, imported_last) if x) if (first or imported_last) else "",
            "lan_cuoi": last, "so_ngay": days,
            "hen_toi": f"{future[0]['ngay']} {future[0].get('gio') or ''}".strip() if future else "",
            "dich_vu_hay": (max(svc, key=svc.get) if svc else "") or prof.get("dich_vu") or "",
            "tho_hay": names.get(max(sty, key=sty.get), "") if sty else "",
            "nguon": items[0].get("nguon") or "quay" if items else "nhap",
            "chi_tieu": sum(prices.get(_name_key(b.get("dich_vu")), 0) for b in visits),
            "ghi_chu": prof.get("ghi_chu") or "", "sinh_nhat": prof.get("sinh_nhat") or "",
            "nam_sinh": prof.get("nam_sinh") or 0,
            "nhan": prof.get("nhan") or [], "nhom": tags,
        })
    out.sort(key=lambda c: (c["lan_cuoi"] or c["lan_dau"]), reverse=True)
    return out


def in_group(c: dict, group: str, today: date) -> bool:
    if group == "tat_ca":
        return True
    if group in ("quen", "moi", "khach_cu", "lau_chua_quay", "hay_bo_hen"):
        return group in c["nhom"]
    if group == "sinh_nhat_thang":
        m = _BDAY_RE.match(c.get("sinh_nhat") or "")
        return bool(m) and int(m.group(2)) == today.month
    if group.startswith("dich_vu:"):
        return _name_key(c.get("dich_vu_hay")) == _name_key(group[8:])
    if group.startswith("nhan:"):
        return group[5:] in (c.get("nhan") or [])
    return False


def history(d: dict, key: str) -> List[dict]:
    names = _stylists(d)
    rows = [b for b in d.get("lich") or [] if _key(b) == key]
    rows.sort(key=lambda b: (b.get("ngay") or "", b.get("gio") or ""), reverse=True)
    return [{"ngay": b.get("ngay"), "gio": b.get("gio"), "dich_vu": b.get("dich_vu"), "tho": names.get(b.get("tho"), b.get("tho")),
             "trang_thai": b.get("trang_thai"), "nguon": b.get("nguon"), "ghi_chu": b.get("ghi_chu") or ""} for b in rows]


def save_profile(d: dict, key: str, body: dict) -> str:
    if not _KEY_RE.match(key or ""):
        return "Khách không hợp lệ."
    prof = dict(_profiles(d).get(key) or {})
    if "ghi_chu" in body:
        prof["ghi_chu"] = sb._clean(body.get("ghi_chu"), 500)
    if "sinh_nhat" in body:
        bd, year = birthday(body.get("sinh_nhat"))
        if bd is None:
            return "Ngày sinh ghi kiểu ngày/tháng/năm, VD 21/7/1990 (năm có thể bỏ trống)."
        prof["sinh_nhat"], prof["nam_sinh"] = bd, year
    if "nhan" in body:
        tags = body.get("nhan") if isinstance(body.get("nhan"), list) else []
        prof["nhan"] = list(dict.fromkeys(t for t in (sb._clean(x, 30) for x in tags[:10]) if t))
    if "ten" in body and sb._clean(body.get("ten"), 60):
        prof["ten"] = sb._clean(body.get("ten"), 60)
    d["khach_ho_so"] = {**_profiles(d), key: prof}
    return ""


# ---------------------------------------------------------------- customer care
def _care_settings(d: dict) -> Dict[str, dict]:
    saved = d.get("cham_khach") if isinstance(d.get("cham_khach"), dict) else {}
    out = {}
    for k, base in CARE_DEFAULT.items():
        mine = saved.get(k) if isinstance(saved.get(k), dict) else {}
        out[k] = {**base, **{x: mine[x] for x in ("bat", "mau", "mau_uon", "mau_nhuom", "so_ngay")
                             if x in mine and (x == "bat" or x in base)}}
    return out


def save_care_settings(d: dict, body: dict) -> str:
    saved = dict(d.get("cham_khach") or {})
    for k in CARE_KINDS:
        x = body.get(k)
        if not isinstance(x, dict):
            continue
        cur = dict(saved.get(k) or {})
        if "bat" in x:
            cur["bat"] = bool(x["bat"])
        for field in ("mau", "mau_uon", "mau_nhuom"):
            if field not in x or field not in CARE_DEFAULT[k]:
                continue
            tpl = re.sub(r"[\x00-\x09\x0b-\x1f<>`]", " ", str(x.get(field) or "")).strip()[:600]
            if not tpl:
                return "Tin nhắn mẫu không được để trống."
            cur[field] = tpl
        if "so_ngay" in x and "so_ngay" in CARE_DEFAULT[k]:
            try:
                n = int(x["so_ngay"])
            except (TypeError, ValueError):
                return "Số ngày phải là số."
            lo, hi = (1, 14) if k == "hoi_tham" else (7, 365)
            if not lo <= n <= hi:
                return ("Số ngày hỏi thăm phải từ 1 đến 14." if k == "hoi_tham"
                        else "Số ngày mời quay lại phải từ 7 đến 365.")
            cur["so_ngay"] = n
        saved[k] = cur
    d["cham_khach"] = saved
    return ""


def care_list(d: dict) -> Tuple[List[dict], int]:
    """Today's care to-do: (items still to send, items done today)."""
    today = _today()
    ts = today.isoformat()
    tomorrow = (today + timedelta(days=1)).isoformat()
    yesterday = (today - timedelta(days=1)).isoformat()
    cfg = _care_settings(d)
    names = _stylists(d)
    done = d.get("cham_gui") if isinstance(d.get("cham_gui"), dict) else {}
    base = {"salon": d.get("ten") or "Salon", "web": _web(d), "hotline": d.get("hotline") or ""}
    cust = {c["key"]: c for c in customers(d)}
    items: List[dict] = []

    def add(kind: str, iid: str, c: dict, why: str, extra: dict, tpl: str = "mau"):
        if not cfg[kind]["bat"] or not c.get("sdt"):
            return
        vals = {**base, "ten": c.get("ten") or "", "so_ngay": c.get("so_ngay") if c.get("so_ngay") is not None else "",
                "dich_vu": (c.get("dich_vu_hay") or "tóc").lower(), "tho": c.get("tho_hay") or "", **extra}
        items.append({"id": iid, "loai": kind, "ten_loai": cfg[kind]["ten"], "key": c["key"], "ten": c.get("ten"),
                      "sdt": c.get("sdt"), "ly_do": why, "tin": _fill(cfg[kind].get(tpl) or cfg[kind]["mau"], vals)})

    ask_after = int(cfg["hoi_tham"].get("so_ngay") or 3)
    ask_day = (today - timedelta(days=ask_after)).isoformat()

    for b in d.get("lich") or []:
        k = _key(b)
        c = cust.get(k)
        if not c:
            continue
        day = str(b.get("ngay") or "")
        extra = {"dich_vu": (b.get("dich_vu") or "").lower(), "gio": b.get("gio") or "", "ngay": _day_text(day, today),
                 "tho": names.get(b.get("tho"), "")}
        if day == tomorrow and b.get("trang_thai") == "moi":
            add("nhac_lich", f"nhac_lich:{b['id']}", c, f"Hẹn {b.get('gio')} ngày mai · {b.get('dich_vu')}", extra)
        elif day == yesterday and _came(b, ts):
            add("cam_on", f"cam_on:{b['id']}", c, f"Đã làm {b.get('dich_vu')} hôm qua", extra)
        if day == ask_day and _came(b, ts):
            svc = _plain_vi(b.get("dich_vu"))
            tpl = "mau_uon" if "uon" in svc else "mau_nhuom" if "nhuom" in svc else "mau"
            add("hoi_tham", f"hoi_tham:{b['id']}", c, f"Làm {b.get('dich_vu')} cách đây {ask_after} ngày",
                {**extra, "so_ngay": ask_after}, tpl)
        elif (b.get("trang_thai") == "khong_den" and (today - timedelta(days=3)).isoformat() <= day < ts
              and not c.get("hen_toi")):
            add("khong_den", f"khong_den:{b['id']}", c, f"Không đến lịch {b.get('gio')} {_day_text(day, today)}", extra)

    back_after = int(cfg["quay_lai"].get("so_ngay") or 45)
    for c in cust.values():
        if c["so_ngay"] is not None and c["so_ngay"] >= back_after and not c["hen_toi"] and c["so_ngay"] <= 730:
            add("quay_lai", f"quay_lai:{c['key']}:{c['lan_cuoi']}", c,
                f"{c['so_ngay']} ngày chưa quay lại · lần trước {c['dich_vu_hay']}", {})
        m = _BDAY_RE.match(c.get("sinh_nhat") or "")
        if m and int(m.group(1)) == today.day and int(m.group(2)) == today.month:
            add("sinh_nhat", f"sinh_nhat:{c['key']}:{today.year}", c, "Sinh nhật hôm nay 🎂", {})

    order = {k: i for i, k in enumerate(CARE_KINDS)}
    # One message per customer and kind: two services yesterday still mean one thank-you. An item already handled
    # (sent or skipped) hides its siblings of the same customer and kind too.
    handled = {(x["loai"], x["key"]) for x in items if x["id"] in done}
    pending, seen = [], set()
    for x in items:
        if x["id"] in done or (x["loai"], x["key"]) in handled or (x["loai"], x["key"]) in seen:
            continue
        seen.add((x["loai"], x["key"]))
        pending.append(x)
    pending.sort(key=lambda x: order[x["loai"]])
    today_start = datetime.combine(today, datetime.min.time(), tzinfo=sb.TZ).timestamp()
    done_today = sum(1 for v in done.values() if isinstance(v, dict) and v.get("kieu") == "gui"
                     and float(v.get("luc") or 0) >= today_start)
    return pending[:MAX_CARE_LIST], done_today


def mark_care(d: dict, iid: str, kind: str, actor: str, info: Optional[dict] = None) -> str:
    """Mark one care item sent / skipped / undone. `info` (the item as care_list built it) keeps who it was for, so the
    care results page can later tell whether that customer booked again."""
    if not re.match(r"^(" + "|".join(CARE_KINDS) + r"):[^\x00-\x1f<>]{1,120}$", iid or ""):
        return "Việc không hợp lệ."
    done = dict(d.get("cham_gui") or {})
    if kind == "hoan_tac":
        done.pop(iid, None)
    elif kind in ("gui", "bo_qua"):
        rec = {"kieu": kind, "luc": int(time.time()), "boi": actor}
        if info:
            rec.update({"key": info.get("key") or "", "ten": info.get("ten") or "", "loai": info.get("loai") or "",
                        "kenh": info.get("kenh") or "tay"})
        done[iid] = rec
    else:
        return "Thao tác không hợp lệ."
    cutoff = time.time() - 400 * 86400
    d["cham_gui"] = {k: v for k, v in done.items() if isinstance(v, dict) and float(v.get("luc") or 0) >= cutoff}
    return ""


# ---------------------------------------------------------------- Zalo send lists
def _send_lists(d: dict) -> List[dict]:
    x = d.get("dot_gui")
    return x if isinstance(x, list) else []


def new_send_list(d: dict, body: dict, actor: str) -> Tuple[Optional[dict], str]:
    text = re.sub(r"[\x00-\x09\x0b-\x1f<>`]", " ", str(body.get("tin") or "")).strip()[:1000]
    if not text:
        return None, "Nhập nội dung tin nhắn."
    group = str(body.get("nhom") or "tat_ca")[:90]
    if group not in GROUPS and not group.startswith(("dich_vu:", "nhan:")):
        return None, "Nhóm khách không hợp lệ."
    today = _today()
    picked = [c for c in customers(d) if c["sdt"] and in_group(c, group, today)]
    keys = body.get("keys")
    if isinstance(keys, list):
        wanted = {str(k) for k in keys}
        picked = [c for c in picked if c["key"] in wanted]
    if not picked:
        return None, "Nhóm này chưa có khách nào có số điện thoại."
    item = {"id": secrets.token_hex(5), "ten": sb._clean(body.get("ten"), 80) or f"Đợt gửi {today.day}/{today.month}",
            "tin": text, "nhom": group, "tao_luc": int(time.time()), "boi": actor,
            "nguoi": [{"key": c["key"], "ten": c["ten"], "sdt": c["sdt"], "gui": 0} for c in picked[:MAX_RECIPIENTS]]}
    d["dot_gui"] = ([item] + _send_lists(d))[:MAX_SEND_LISTS]
    return item, ""


def send_list_summary(x: dict) -> dict:
    people = x.get("nguoi") or []
    return {"id": x["id"], "ten": x.get("ten"), "tin": x.get("tin"), "nhom": x.get("nhom"), "tao_luc": x.get("tao_luc"),
            "boi": x.get("boi"), "tong": len(people), "da_gui": sum(1 for p in people if p.get("gui"))}


def personal(text: str, d: dict, person: dict) -> str:
    return _fill(text, {"ten": person.get("ten") or "", "salon": d.get("ten") or "Salon", "web": _web(d),
                        "hotline": d.get("hotline") or ""})


# ---------------------------------------------------------------- report
def report(d: dict, start: str, end: str) -> dict:
    today = _today().isoformat()
    prices, names = _prices(d), _stylists(d)
    first_visit: Dict[str, str] = {}
    for b in d.get("lich") or []:
        k = _key(b)
        if k and _came(b, today):
            first_visit[k] = min(first_visit.get(k, "9999"), str(b.get("ngay") or ""))

    def totals(a: str, z: str) -> dict:
        rows = [b for b in d.get("lich") or [] if a <= str(b.get("ngay") or "") <= z]
        came = [b for b in rows if _came(b, today)]
        return {"lich": sum(1 for b in rows if b.get("trang_thai") != "huy"), "den": len(came),
                "khong_den": sum(1 for b in rows if b.get("trang_thai") == "khong_den"),
                "huy": sum(1 for b in rows if b.get("trang_thai") == "huy"),
                "doanh_thu": sum(prices.get(_name_key(b.get("dich_vu")), 0) for b in came), "_rows": rows, "_came": came}

    cur = totals(start, end)
    span = (date.fromisoformat(end) - date.fromisoformat(start)).days + 1
    p_end = date.fromisoformat(start) - timedelta(days=1)
    prev = totals((p_end - timedelta(days=span - 1)).isoformat(), p_end.isoformat())
    rows, came = cur.pop("_rows"), cur.pop("_came")
    prev.pop("_rows"), prev.pop("_came")
    keys = {_key(b) for b in came if _key(b)}
    new = sum(1 for k in keys if start <= first_visit.get(k, "") <= end)
    by_src: Dict[str, int] = {}
    by_sty: Dict[str, dict] = {}
    by_svc: Dict[str, dict] = {}
    by_day: Dict[str, dict] = {}
    by_hour: Dict[str, int] = {}
    for b in rows:
        if b.get("trang_thai") == "huy":
            continue
        by_src[b.get("nguon") or "quay"] = by_src.get(b.get("nguon") or "quay", 0) + 1
        ok = _came(b, today)
        money = prices.get(_name_key(b.get("dich_vu")), 0) if ok else 0
        for table, label in ((by_sty, names.get(b.get("tho"), b.get("tho") or "")), (by_svc, b.get("dich_vu") or "")):
            r = table.setdefault(label, {"ten": label, "lich": 0, "den": 0, "doanh_thu": 0})
            r["lich"] += 1
            r["den"] += int(ok)
            r["doanh_thu"] += money
        day = by_day.setdefault(b.get("ngay"), {"ngay": b.get("ngay"), "lich": 0, "den": 0})
        day["lich"] += 1
        day["den"] += int(ok)
        h = str(b.get("gio") or "")[:2]
        if h.isdigit():
            by_hour[h] = by_hour.get(h, 0) + 1
    return {"tu": start, "den": end, **cur, "khach": len(keys), "khach_moi": new, "khach_cu": len(keys) - new,
            "truoc": prev, "theo_nguon": by_src,
            "theo_tho": sorted(by_sty.values(), key=lambda r: -r["lich"]),
            "theo_dich_vu": sorted(by_svc.values(), key=lambda r: -r["lich"]),
            "theo_ngay": sorted(by_day.values(), key=lambda r: r["ngay"]),
            "theo_gio": dict(sorted(by_hour.items()))}


# ---------------------------------------------------------------- Page posts
def _pages_all() -> List[dict]:
    import channel_accounts
    return [{"id": a["id"], "ten": (a.get("meta") or {}).get("bot_name") or a.get("label") or a.get("external_id"),
             "page_id": a.get("external_id") or "", "bo_nao": a.get("brain") or ""}
            for a in channel_accounts.list_accounts("messenger")]


def salon_pages(d: dict) -> List[dict]:
    chosen = [x for x in d.get("fanpage") or [] if isinstance(x, str)]
    return [p for p in _pages_all() if p["id"] in chosen]


def _page_token(account_id: str) -> str:
    import channel_accounts
    parts = (channel_accounts.get_token(account_id) or "").split()
    return parts[1] if len(parts) >= 2 else ""


async def graph_post(path: str, data: dict, files: Optional[dict] = None) -> dict:
    """One Graph API POST. Kept as a module function so tests can replace it (no network in tests)."""
    import messenger_bot
    async with httpx.AsyncClient(timeout=60) as client:
        r = await client.post(f"{messenger_bot.GRAPH}/{path}", data=data, files=files)
    try:
        j = r.json()
    except ValueError:
        j = {}
    if r.status_code >= 400 or "error" in j:
        err = (j.get("error") or {}) if isinstance(j, dict) else {}
        raise RuntimeError(_fb_error(err, r.status_code))
    return j


def _fb_error(err: dict, status: int) -> str:
    code = err.get("code")
    if code in (10, 200, 3, 190) or "permission" in str(err.get("message") or "").lower():
        return ("Page chưa cho Hana đăng bài. Anh Huy cần kết nối lại Page (Đăng nhập bằng Facebook) và tích quyền "
                "quản lý bài viết.")
    if code == 100 and "scheduled" in str(err.get("message") or "").lower():
        return "Giờ hẹn đăng phải sau ít nhất 10 phút và trong vòng 28 ngày."
    return "Facebook từ chối: " + str(err.get("message") or f"lỗi {status}")[:200]


def _when(raw: Any) -> Tuple[int, str]:
    """A "2026-12-10T09:30" schedule time -> (unix time, error). Empty -> (0, "") = post now."""
    if not raw:
        return 0, ""
    try:
        when = int(datetime.strptime(str(raw)[:16], "%Y-%m-%dT%H:%M").replace(tzinfo=sb.TZ).timestamp())
    except ValueError:
        return 0, "Giờ hẹn đăng không hợp lệ."
    if not time.time() + 600 <= when <= time.time() + 28 * 86400:
        return 0, "Giờ hẹn đăng phải sau ít nhất 10 phút và trong vòng 28 ngày."
    return when, ""


async def publish(d: dict, slug: str, body: dict, actor: str,
                  drive_files: Optional[List[dict]] = None) -> Tuple[dict, str]:
    """Post text + photos to one of the salon's Pages, now or scheduled. Photos come from the salon's uploaded media
    (`anh`, urls) and/or from the salon's own Google Drive (`drive_files`: [{id, ten, bytes, mime}], fetched once by
    the caller and only held in memory: nothing from Drive is kept on this server)."""
    pages = {p["id"]: p for p in salon_pages(d)}
    page = pages.get(str(body.get("trang") or ""))
    if not page:
        return {}, "Chọn Page để đăng (anh Huy gắn Page cho salon trước)."
    text = re.sub(r"[\x00-\x09\x0b-\x1f]", " ", str(body.get("noi_dung") or "")).strip()[:5000]
    media = {x.get("url"): x for x in d.get("anh") or [] if x.get("loai") == "anh"}
    drive_files = list(drive_files or [])[:MAX_POST_PHOTOS]
    photos = [u for u in (body.get("anh") or [])[:MAX_POST_PHOTOS - len(drive_files)] if isinstance(u, str) and u in media]
    if not text and not photos and not drive_files:
        return {}, "Viết nội dung hoặc chọn ít nhất một ảnh."
    when, err = _when(body.get("hen_luc"))
    if err:
        return {}, err
    token = _page_token(page["id"])
    if not token or not page["page_id"]:
        return {}, "Page chưa có mã kết nối. Anh Huy kết nối lại Page trong Hana."
    try:
        sources = []
        for u in photos:
            f = sb._media_file(slug, u.replace("media/", "", 1))
            if f is not None:
                sources.append((f.name, f.read_bytes(), "image/jpeg"))
        sources += [(x.get("ten") or "anh.jpg", x["bytes"], x.get("mime") or "image/jpeg") for x in drive_files]
        fbids = []
        for src in sources:
            res = await graph_post(f"{page['page_id']}/photos",
                                   {"published": "false", "temporary": "true" if when else "false", "access_token": token},
                                   {"source": src})
            fbids.append(res.get("id"))
        data: Dict[str, Any] = {"message": text, "access_token": token}
        for i, fid in enumerate(x for x in fbids if x):
            data[f"attached_media[{i}]"] = '{"media_fbid":"%s"}' % fid
        if when:
            data.update({"published": "false", "scheduled_publish_time": str(when)})
        res = await graph_post(f"{page['page_id']}/feed", data)
        post = {"fb_id": res.get("id") or "", "trang_thai": "da_hen" if when else "da_dang", "loi": ""}
    except Exception as e:  # noqa: BLE001
        post = {"fb_id": "", "trang_thai": "loi", "loi": str(e)[:300]}
    item = {"id": secrets.token_hex(5), "trang": page["id"], "ten_trang": page["ten"], "noi_dung": text, "anh": photos,
            "anh_drive": [{"id": x.get("id"), "ten": x.get("ten")} for x in drive_files],
            "hen_luc": when, "luc": int(time.time()), "boi": actor, **post}
    return item, ""


def post_targets(body: dict) -> Tuple[List[dict], str]:
    """The Pages one post goes to: `trang_ds: [{trang, hen_luc}]` (one time per Page), or the old single `trang`."""
    raw = body.get("trang_ds")
    if not isinstance(raw, list):
        raw = [{"trang": body.get("trang"), "hen_luc": body.get("hen_luc")}]
    out, seen = [], set()
    for x in raw[:5]:
        if not isinstance(x, dict) or not str(x.get("trang") or "") or x.get("trang") in seen:
            continue
        seen.add(x["trang"])
        _w, err = _when(x.get("hen_luc"))
        if err:
            return [], err
        out.append({"trang": str(x["trang"]), "hen_luc": x.get("hen_luc") or ""})
    return (out, "") if out else ([], "Chọn ít nhất một Page để đăng.")


# ---------------------------------------------------------------- complaints from the Page (owner 2026-12-05)
# The Page assistant only marks a message ([BAO_CHU] PHÀN NÀN:/CẦN NGƯỜI:, see chatbot_runtime._CAU_PHAN_NAN). Hana then:
# sends the customer a holding line, hands the chat to staff, writes an alert the salon sees on /salon, and posts a fixed
# message to the salon's Zalo group when Hana's owner has plugged one in (d["zalo_bao"]). The assistant never sends it.
ALERT_GAP_S = 1800          # one alert per customer per 30 minutes: five angry messages in a row ring once
MAX_ALERTS = 200
ALERT_KINDS = {"phan_nan": "KHÁCH PHÀN NÀN", "can_nguoi": "CẦN NGƯỜI TRẢ LỜI"}
COMPLAINT_DEFAULT = {
    "bat": True,
    "cau_phan_nan": "Dạ {salon} rất xin lỗi mình về trải nghiệm chưa tốt ạ. Quản lý salon sẽ liên hệ lại mình ngay để "
                    "hỗ trợ ạ.",
    "cau_can_nguoi": "Dạ câu này em xin phép chuyển quản lý salon trả lời mình ngay ạ, mình chờ em một chút nhé.",
}
_SALON_OF: Dict[str, Any] = {"at": 0.0, "map": {}}


def complaint_settings(d: dict) -> dict:
    cur = d.get("phan_nan") if isinstance(d.get("phan_nan"), dict) else {}
    return {**COMPLAINT_DEFAULT, **{k: v for k, v in cur.items() if k in COMPLAINT_DEFAULT}}


def save_complaint_settings(d: dict, body: dict) -> str:
    cur = complaint_settings(d)
    if "bat" in body:
        cur["bat"] = body.get("bat") is True
    for k in ("cau_phan_nan", "cau_can_nguoi"):
        if k in body:
            t = sb._clean(body.get(k), 500)
            if not t:
                return "Câu trả lời khách không được để trống."
            cur[k] = t
    d["phan_nan"] = cur
    return ""


def salon_of_account(account_id: str) -> str:
    """The salon whose Page is this channel account, "" when none (or its complaint flow is off). Cached 30 s."""
    now = time.time()
    if now - _SALON_OF["at"] > 30:
        m = {}
        for slug in sb._slugs():
            d = sb._load(slug) or {}
            if not complaint_settings(d)["bat"]:
                continue
            for aid in d.get("fanpage") or []:
                if isinstance(aid, str):
                    m.setdefault(aid, slug)
        _SALON_OF.update(at=now, map=m)
    return _SALON_OF["map"].get(str(account_id or ""), "")


def _turn_account(cfg: dict, meta: dict) -> str:
    aid = str((meta or {}).get("account_id") or "")
    if not aid:
        ds = (cfg or {}).get("accounts") or []
        aid = str((ds[0] or {}).get("id") if ds and isinstance(ds[0], dict) else (ds[0] if ds else "")) or ""
    return aid


def complaint_scope(cfg: dict, meta: dict) -> bool:
    """chatbot_runtime hook: a PRIVATE chat on a salon's Page."""
    if str((meta or {}).get("chat_type") or "private") != "private":
        return False
    return bool(salon_of_account(_turn_account(cfg, meta)))


def _split_note(note: str) -> Tuple[str, str]:
    t = " ".join(str(note or "").split())
    for kind, heads in (("phan_nan", ("PHÀN NÀN", "PHAN NAN")), ("can_nguoi", ("CẦN NGƯỜI", "CAN NGUOI"))):
        for h in heads:
            if t.upper().startswith(h):
                return kind, t[len(h):].lstrip(" :-–").strip()
    return "can_nguoi", t


def zalo_text(d: dict, a: dict) -> str:
    """The fixed message for the Zalo group. Nothing in it is written by the assistant except its one-line note."""
    when = datetime.fromtimestamp(a["luc"], sb.TZ).strftime("%H:%M %d/%m")
    lines = [("⚠️ " if a["loai"] == "phan_nan" else "❓ ") + ALERT_KINDS[a["loai"]] + f" ({a.get('ten_trang') or 'Page'})",
             f"Khách: {a.get('khach') or 'Khách'}", f"Lúc: {when}", f'Khách nhắn: "{a.get("tin") or ""}"']
    if a.get("ghi_chu"):
        lines.append(f"Tóm tắt: {a['ghi_chu']}")
    lines.append("Trợ lý đã dừng ở cuộc chat này, nhân viên vào Hộp thư trên trang salon để trả lời khách.")
    return "\n".join(lines)


async def zalo_send(conn_id: str, thread_id: str, text: str) -> Tuple[bool, str]:
    """Send one text to a Zalo GROUP through Hana's own Zalo connection. Kept as a module function so tests replace it."""
    import zalo_cli
    conn, why = zalo_cli.pick_connection(zalo_cli.connections(), conn_id)
    if conn is None:
        return False, "Nick Zalo đã nối không còn bật: " + why
    ok, _data, err = await zalo_cli.run_cli(conn, ["msg", "send"], [thread_id, text], ["-t", "1"], timeout=40)
    return ok, ("" if ok else (err or "Zalo không gửi được"))[:300]


def zalo_all() -> List[dict]:
    """Every Zalo nick plugged into Hana. Module function so tests replace it."""
    try:
        import zalo_cli
        return [{"id": c["id"], "ten": c["label"]} for c in zalo_cli.connections()]
    except Exception:  # noqa: BLE001
        return []


def salon_nicks(d: dict) -> List[dict]:
    """The Zalo nicks Hana's owner handed to this salon (field "zalo_nick"); the salon never sees the owner's other nicks."""
    chosen = [x for x in d.get("zalo_nick") or [] if isinstance(x, str)]
    return [n for n in zalo_all() if n["id"] in chosen]


async def zalo_groups(conn_id: str) -> Tuple[List[dict], str]:
    """The groups a nick is in: `([{id, ten, so_nguoi}], error)`. Module function so tests replace it."""
    import zalo_cli
    conn, why = zalo_cli.pick_connection(zalo_cli.connections(), conn_id)
    if conn is None:
        return [], "Nick Zalo không còn bật: " + why
    ok, data, err = await zalo_cli.run_cli(conn, ["group", "list"], timeout=60)
    if not ok:
        return ([], "") if "no groups" in (err or "").lower() else ([], (err or "Zalo không trả danh sách nhóm")[:300])
    rows = data if isinstance(data, list) else []
    out = [{"id": re.sub(r"\D", "", str(g.get("threadId") or "")), "ten": str(g.get("name") or "?")[:80],
            "so_nguoi": int(g.get("memberCount") or 0)} for g in rows if isinstance(g, dict)]
    return sorted([g for g in out if g["id"]], key=lambda g: g["ten"].lower()), ""


def _zalo_target(d: dict) -> dict:
    z = d.get("zalo_bao") if isinstance(d.get("zalo_bao"), dict) else {}
    return z if z.get("nhom_id") else {}


async def _push_zalo(slug: str, alert_id: str) -> None:
    d = sb._load(slug) or {}
    z = _zalo_target(d)
    a = next((x for x in d.get("canh_bao") or [] if x.get("id") == alert_id), None)
    if not z or a is None:
        return
    try:
        ok, err = await zalo_send(z.get("conn_id") or "", z["nhom_id"], zalo_text(d, a))
    except Exception as e:  # noqa: BLE001
        ok, err = False, f"{type(e).__name__}: {e}"[:300]
    with sb._LOCK:
        d = sb._load(slug)
        if d is None:
            return
        for x in d.get("canh_bao") or []:
            if x.get("id") == alert_id:
                x["zalo"], x["zalo_loi"] = ("da_gui", "") if ok else ("loi", err)
        sb._save(slug, d)


def complaint_handle(cfg: dict, meta: dict, text: str, note: str, ctx: dict) -> dict:
    """chatbot_runtime hook: write the alert, start the Zalo message, give back the holding line and hand to staff."""
    slug = salon_of_account(_turn_account(cfg, meta))
    if not slug:
        return {}
    kind, summary = _split_note(note)
    chat = str((ctx or {}).get("chat_id") or (meta or {}).get("chat_id") or "")
    now = int(time.time())
    page = next((p for p in _pages_all() if p["id"] == _turn_account(cfg, meta)), {})
    with sb._LOCK:
        d = sb._load(slug)
        if d is None:
            return {}
        st = complaint_settings(d)
        alerts = list(d.get("canh_bao") or [])
        recent = next((x for x in alerts if x.get("chat_id") == chat and now - int(x.get("luc") or 0) < ALERT_GAP_S
                       and not x.get("xong")), None)
        new = None
        if recent is None:
            new = {"id": secrets.token_hex(5), "loai": kind, "luc": now, "chat_id": chat,
                   "conv_id": int((ctx or {}).get("conversation_id") or 0), "bot_id": str((cfg or {}).get("id") or ""),
                   "khach": sb._clean((meta or {}).get("user_name"), 80) or "Khách",
                   "tin": sb._clean(text, 400), "ghi_chu": sb._clean(summary, 300),
                   "ten_trang": sb._clean(page.get("ten"), 80),
                   "zalo": "dang_gui" if _zalo_target(d) else "chua_noi", "zalo_loi": "", "xong": False}
            d["canh_bao"] = ([new] + alerts)[:MAX_ALERTS]
            sb._save(slug, d)
        reply = _fill(st["cau_phan_nan" if kind == "phan_nan" else "cau_can_nguoi"],
                      {"salon": d.get("ten") or "Salon", "ten": "", "web": _web(d), "hotline": d.get("hotline") or ""})
    if new is not None and new["zalo"] == "dang_gui":
        import asyncio
        try:
            asyncio.get_running_loop().create_task(_push_zalo(slug, new["id"]))
        except RuntimeError:
            pass
    return {"reply": reply, "human": True, "alert": (new or recent or {}).get("id")}


def _plain(t: Any) -> str:
    t = unicodedata.normalize("NFC", str(t or "")).lower()
    t = re.sub(r"\{[a-z_]+\}", " ", t)
    return " ".join(re.sub(r"[^\w\s]", " ", t).split())


def complaint_holding(cfg: dict, meta: dict, reply: str) -> str:
    """chatbot_runtime hook: the Agent sent the salon's own holding line itself (instead of [BAO_CHU]). Returns the note
    for the alert, "" when the reply is an ordinary answer. Compared loosely: the model may add or drop a word."""
    import difflib
    slug = salon_of_account(_turn_account(cfg, meta))
    d = sb._load(slug) if slug else None
    if not d:
        return ""
    got = _plain(reply)
    if not got:
        return ""
    st = complaint_settings(d)
    for key, head in (("cau_phan_nan", "PHÀN NÀN"), ("cau_can_nguoi", "CẦN NGƯỜI")):
        want = _plain(_fill(st[key], {"salon": d.get("ten") or "Salon", "ten": "", "web": "", "hotline": ""}))
        if not want:
            continue
        if want in got or got in want and len(got) >= len(want) * 0.6 \
                or difflib.SequenceMatcher(None, want, got).ratio() >= 0.8:
            return f"{head}: trợ lý tự gửi câu {'xin lỗi' if head == 'PHÀN NÀN' else 'báo chờ'}, cần người xem tin khách"
    return ""


def alerts_view(d: dict) -> dict:
    items = list(d.get("canh_bao") or [])
    return {"canh_bao": items[:100], "chua_xu_ly": sum(1 for x in items if not x.get("xong")),
            "cai_dat": complaint_settings(d),
            "zalo": {k: v for k, v in (_zalo_target(d) or {}).items() if k in ("ten_nhom", "nhom_id", "conn_id")}}


# ---------------------------------------------------------------- routes
def _owner(request: Request) -> bool:
    deps = sb._DEPS
    st = deps.staff_of(request) if deps and deps.staff_of else None
    return st is None or bool(deps and deps.owner_ok and deps.owner_ok(request))


def _range(start: str, end: str) -> Tuple[str, str]:
    today = _today()
    start = start if sb._DATE_RE.match(start or "") else today.replace(day=1).isoformat()
    end = end if sb._DATE_RE.match(end or "") else today.isoformat()
    if end < start:
        start, end = end, start
    if (date.fromisoformat(end) - date.fromisoformat(start)).days > 400:
        start = (date.fromisoformat(end) - timedelta(days=400)).isoformat()
    return start, end


def register(app) -> None:
    bad = lambda msg, code=400: JSONResponse({"error": msg}, status_code=code)  # noqa: E731

    def opened(request: Request, slug: str):
        if (r := sb._refused(request, slug)):
            return None, r
        d = sb._load(slug)
        return (d, None) if d is not None else (None, sb._no_salon())

    # customers
    @app.get("/salon/api/{slug}/khach")
    def _customers(request: Request, slug: str):
        d, r = opened(request, slug)
        if r:
            return r
        cs = customers(d)
        return {"ok": True, "khach": cs, "dich_vu": [x.get("ten") for x in d.get("dich_vu") or [] if x.get("ten")],
                "nhan": sorted({t for c in cs for t in c["nhan"]}),
                "quay_lai_sau": int(_care_settings(d)["quay_lai"].get("so_ngay") or 45)}

    @app.get("/salon/api/{slug}/khach/lich-su")
    def _customer_history(request: Request, slug: str, key: str = ""):
        d, r = opened(request, slug)
        if r:
            return r
        return {"ok": True, "lich": history(d, key)}

    @app.post("/salon/api/{slug}/khach/ho-so")
    async def _customer_save(request: Request, slug: str):
        if (r := sb._refused(request, slug)):
            return r
        body = await sb._json_body(request)
        with sb._LOCK:
            d = sb._load(slug)
            if d is None:
                return sb._no_salon()
            err = save_profile(d, str(body.get("key") or ""), body)
            if err:
                return bad(err)
            sb._save(slug, d)
        return {"ok": True}

    @app.post("/salon/api/{slug}/khach/doc-file")
    async def _customer_file(request: Request, slug: str):
        """Read an uploaded .xlsx / .csv into rows of cell text, for the import preview. Nothing is stored."""
        if (r := sb._refused(request, slug)):
            return r
        raw = await request.body()
        if len(raw) > 8 * 1024 * 1024:
            return bad("File quá lớn (tối đa 8 MB).", 413)
        kind = "xlsx" if raw[:2] == b"PK" else "csv"
        try:
            rows = read_sheet(raw, kind)
        except Exception:  # noqa: BLE001
            return bad("Không đọc được file. Lưu file Excel dạng .xlsx hoặc .csv rồi thử lại.")
        return {"ok": True, "dong": [[sb._clean(c, 120) for c in row[:12]] for row in rows]}

    @app.post("/salon/api/{slug}/khach/nhap")
    async def _customer_import(request: Request, slug: str):
        if (r := sb._refused(request, slug)):
            return r
        body = await sb._json_body_big(request)
        rows = body.get("rows") if isinstance(body.get("rows"), list) else []
        save = body.get("luu") is True
        with sb._LOCK:
            d = sb._load(slug)
            if d is None:
                return sb._no_salon()
            res = import_rows(d, rows, save)
            if save and (res["moi"] or res["cap_nhat"]):
                sb._save(slug, d)
        return {"ok": True, **res, "da_luu": save}

    # customer care
    @app.get("/salon/api/{slug}/cham-khach")
    def _care(request: Request, slug: str):
        d, r = opened(request, slug)
        if r:
            return r
        items, done_today = care_list(d)
        import salon_cskh
        return {"ok": True, "viec": items, "da_gui_hom_nay": done_today, "cai_dat": _care_settings(d),
                "tu_gui": salon_cskh.auto_settings(d), "tu_gui_loi": salon_cskh._skipped(d), "nick_zalo": salon_nicks(d)}

    @app.post("/salon/api/{slug}/cham-khach/danh-dau")
    async def _care_mark(request: Request, slug: str):
        if (r := sb._refused(request, slug)):
            return r
        body = await sb._json_body(request)
        with sb._LOCK:
            d = sb._load(slug)
            if d is None:
                return sb._no_salon()
            iid = str(body.get("id") or "")
            info = next((x for x in care_list(d)[0] if x["id"] == iid), None)
            err = mark_care(d, iid, str(body.get("kieu") or ""), sb._actor(request), info)
            if err:
                return bad(err)
            sb._save(slug, d)
        return {"ok": True}

    @app.post("/salon/api/{slug}/cham-khach/cai-dat")
    async def _care_settings_save(request: Request, slug: str):
        if (r := sb._refused(request, slug)):
            return r
        body = await sb._json_body(request)
        with sb._LOCK:
            d = sb._load(slug)
            if d is None:
                return sb._no_salon()
            err = save_care_settings(d, body)
            if err:
                return bad(err)
            sb._save(slug, d)
        return {"ok": True, "cai_dat": _care_settings(d)}

    # Zalo send lists
    @app.get("/salon/api/{slug}/dot-gui")
    def _lists(request: Request, slug: str):
        d, r = opened(request, slug)
        if r:
            return r
        return {"ok": True, "dot": [send_list_summary(x) for x in _send_lists(d)]}

    @app.post("/salon/api/{slug}/dot-gui")
    async def _list_new(request: Request, slug: str):
        if (r := sb._refused(request, slug)):
            return r
        body = await sb._json_body(request)
        with sb._LOCK:
            d = sb._load(slug)
            if d is None:
                return sb._no_salon()
            item, err = new_send_list(d, body, sb._actor(request))
            if err:
                return bad(err)
            sb._save(slug, d)
        return {"ok": True, "dot": send_list_summary(item)}

    @app.get("/salon/api/{slug}/dot-gui/{lid}")
    def _list_get(request: Request, slug: str, lid: str):
        d, r = opened(request, slug)
        if r:
            return r
        x = next((x for x in _send_lists(d) if x.get("id") == lid), None)
        if x is None:
            return bad("Không tìm thấy đợt gửi.", 404)
        return {"ok": True, "dot": send_list_summary(x),
                "nguoi": [{**p, "tin": personal(x.get("tin") or "", d, p)} for p in x.get("nguoi") or []]}

    @app.post("/salon/api/{slug}/dot-gui/{lid}/gui")
    async def _list_mark(request: Request, slug: str, lid: str):
        if (r := sb._refused(request, slug)):
            return r
        body = await sb._json_body(request)
        with sb._LOCK:
            d = sb._load(slug)
            if d is None:
                return sb._no_salon()
            x = next((x for x in _send_lists(d) if x.get("id") == lid), None)
            p = next((p for p in (x or {}).get("nguoi") or [] if p.get("key") == body.get("key")), None)
            if p is None:
                return bad("Không tìm thấy khách trong đợt gửi.", 404)
            p["gui"] = int(time.time()) if body.get("da_gui", True) else 0
            sb._save(slug, d)
        return {"ok": True}

    @app.post("/salon/api/{slug}/dot-gui/{lid}/xoa")
    def _list_delete(request: Request, slug: str, lid: str):
        if (r := sb._refused(request, slug)):
            return r
        with sb._LOCK:
            d = sb._load(slug)
            if d is None:
                return sb._no_salon()
            d["dot_gui"] = [x for x in _send_lists(d) if x.get("id") != lid]
            sb._save(slug, d)
        return {"ok": True}

    # report
    @app.get("/salon/api/{slug}/bao-cao")
    def _report(request: Request, slug: str, start: str = Query("", alias="tu"), end: str = Query("", alias="den")):
        d, r = opened(request, slug)
        if r:
            return r
        start, end = _range(start, end)
        return {"ok": True, **report(d, start, end)}

    # Page posts
    @app.get("/salon/api/{slug}/trang")
    def _pages(request: Request, slug: str):
        d, r = opened(request, slug)
        if r:
            return r
        out = {"ok": True, "trang": salon_pages(d), "bai": (d.get("bai_dang") or [])[:MAX_POSTS], "chu": _owner(request)}
        if out["chu"]:
            out["tat_ca"] = _pages_all()
        return out

    @app.post("/salon/api/{slug}/trang")
    async def _pages_save(request: Request, slug: str):
        if (r := sb._refused(request, slug)):
            return r
        if not _owner(request):
            return bad("Chỉ anh Huy gắn Page cho salon.", 403)
        body = await sb._json_body(request)
        known = {p["id"] for p in _pages_all()}
        ids = [x for x in (body.get("ids") or []) if isinstance(x, str) and x in known][:5]
        with sb._LOCK:
            d = sb._load(slug)
            if d is None:
                return sb._no_salon()
            d["fanpage"] = ids
            sb._save(slug, d)
        return {"ok": True, "trang": salon_pages(d)}

    @app.post("/salon/api/{slug}/dang-bai")
    async def _post(request: Request, slug: str):
        """One post to one or several of the salon's Pages, each now or at its own time."""
        if (r := sb._refused(request, slug)):
            return r
        body = await sb._json_body(request)
        d = sb._load(slug)
        if d is None:
            return sb._no_salon()
        targets, err = post_targets(body)
        if err:
            return bad(err)
        known = {p["id"] for p in salon_pages(d)}
        if any(t["trang"] not in known for t in targets):
            return bad("Chọn Page để đăng (anh Huy gắn Page cho salon trước).")
        drive_ids = [str(x) for x in (body.get("anh_drive") or []) if isinstance(x, str)][:MAX_POST_PHOTOS]
        drive_files: List[dict] = []
        if drive_ids:
            import salon_cskh
            drive_files, err = await salon_cskh.drive_fetch(slug, drive_ids)
            if err:
                return bad(err, 502)
        items, errors = [], []
        for t in targets:
            item, err = await publish(d, slug, {**body, **t}, sb._actor(request), drive_files)
            if err:
                errors.append(err)
            else:
                items.append(item)
        if items:
            with sb._LOCK:
                d = sb._load(slug)
                d["bai_dang"] = (items[::-1] + list(d.get("bai_dang") or []))[:MAX_POSTS]
                sb._save(slug, d)
        failed = [x for x in items if x["trang_thai"] == "loi"]
        if not items:
            return bad(errors[0] if errors else "Không đăng được.")
        if failed or errors:
            msg = "; ".join([f"{x['ten_trang']}: {x['loi']}" for x in failed] + errors)
            return JSONResponse({"error": msg, "bai": items[0], "ds": items}, status_code=502)
        return {"ok": True, "bai": items[0], "ds": items}

    # complaints from the Page
    @app.get("/salon/api/{slug}/canh-bao")
    def _alerts(request: Request, slug: str):
        d, r = opened(request, slug)
        if r:
            return r
        out = {"ok": True, **alerts_view(d), "chu": _owner(request), "nick_zalo": salon_nicks(d)}
        if out["chu"]:
            out["tat_ca_nick"] = zalo_all()
        return out

    @app.post("/salon/api/{slug}/canh-bao/nick")
    async def _alert_nicks(request: Request, slug: str):
        """Hana's owner hands Zalo nicks to the salon; the salon then picks the alert group itself."""
        if (r := sb._refused(request, slug)):
            return r
        if not _owner(request):
            return bad("Chỉ anh Huy giao nick Zalo cho salon.", 403)
        body = await sb._json_body(request)
        known = {n["id"] for n in zalo_all()}
        ids = [x for x in (body.get("ids") or []) if isinstance(x, str) and x in known][:5]
        with sb._LOCK:
            d = sb._load(slug)
            if d is None:
                return sb._no_salon()
            d["zalo_nick"] = ids
            sb._save(slug, d)
        return {"ok": True, "nick_zalo": salon_nicks(d)}

    @app.get("/salon/api/{slug}/canh-bao/nhom")
    async def _alert_groups(request: Request, slug: str, conn_id: str = ""):
        d, r = opened(request, slug)
        if r:
            return r
        if not _owner(request) and conn_id not in {n["id"] for n in salon_nicks(d)}:
            return bad("Nick Zalo này chưa được giao cho salon.", 403)
        groups, err = await zalo_groups(conn_id)
        if err:
            return bad("Chưa lấy được danh sách nhóm: " + err, 502)
        return {"ok": True, "nhom": groups}

    @app.post("/salon/api/{slug}/canh-bao/xu-ly")
    async def _alert_done(request: Request, slug: str):
        if (r := sb._refused(request, slug)):
            return r
        body = await sb._json_body(request)
        with sb._LOCK:
            d = sb._load(slug)
            if d is None:
                return sb._no_salon()
            hit = next((x for x in d.get("canh_bao") or [] if x.get("id") == str(body.get("id") or "")), None)
            if hit is None:
                return bad("Không tìm thấy báo động này.", 404)
            hit["xong"] = body.get("xong") is not False
            hit["xong_boi"], hit["xong_luc"] = (sb._actor(request), int(time.time())) if hit["xong"] else ("", 0)
            sb._save(slug, d)
            return {"ok": True, **alerts_view(d)}

    @app.post("/salon/api/{slug}/canh-bao/cai-dat")
    async def _alert_settings(request: Request, slug: str):
        if (r := sb._refused(request, slug)):
            return r
        body = await sb._json_body(request)
        with sb._LOCK:
            d = sb._load(slug)
            if d is None:
                return sb._no_salon()
            err = save_complaint_settings(d, body)
            if err:
                return bad(err)
            sb._save(slug, d)
            _SALON_OF["at"] = 0.0
            return {"ok": True, **alerts_view(d)}

    @app.post("/salon/api/{slug}/canh-bao/zalo")
    async def _alert_zalo(request: Request, slug: str):
        """The salon (or Hana's owner) plugs in the alert group: one of the salon's nicks + a group id. Empty group id unplugs it."""
        if (r := sb._refused(request, slug)):
            return r
        body = await sb._json_body(request)
        gid = re.sub(r"\D", "", str(body.get("nhom_id") or ""))[:30]
        with sb._LOCK:
            d = sb._load(slug)
            if d is None:
                return sb._no_salon()
            if gid and not _owner(request) and str(body.get("conn_id") or "") not in {n["id"] for n in salon_nicks(d)}:
                return bad("Chọn một nick Zalo đã được giao cho salon.", 403)
            if gid:
                d["zalo_bao"] = {"conn_id": sb._clean(body.get("conn_id"), 60), "nhom_id": gid,
                                 "ten_nhom": sb._clean(body.get("ten_nhom"), 80) or "Nhóm salon"}
            else:
                d.pop("zalo_bao", None)
            sb._save(slug, d)
            view = alerts_view(d)
        if gid and body.get("thu") is True:
            ok, err = await zalo_send(d["zalo_bao"]["conn_id"], gid,
                                      "✅ Hana đã nối nhóm này để nhận báo động khi khách phàn nàn trên Page.")
            if not ok:
                return JSONResponse({"error": "Đã lưu nhưng gửi thử không được: " + err, **view}, status_code=502)
        return {"ok": True, **view}

    import salon_cskh
    salon_cskh.register(app, opened, bad)
    import salon_drive          # posts read from one Drive folder per Page (2026-12-16)
    salon_drive.register(app, opened, bad)

    try:
        import chatbot_runtime
        chatbot_runtime.add_escalation_hook(complaint_scope, complaint_handle, complaint_holding)
    except Exception as e:  # noqa: BLE001 - the salon pages work without the complaint flow
        print(f"[salon] complaint hook not registered: {type(e).__name__}: {e}")
