"""Salon booking book + public salon web on its own domain (2026-12-04, salon_booking.py).

    python tests/run.py salon_booking      (no network)

Pins:
1. /w/<slug>/ is public: the web, its images and the booking door open with no sign-in; the web is switched to real data;
2. the booking door shows busy TIMES only (no name, no phone) and refuses overlaps, closed hours, bad phones; the
   duration comes from the salon's own service list, not from the browser;
3. the salon's own domain maps every path under /w/<slug>/, so no owner route of Hana is reachable through it;
4. the owner API and the /lich-hen page need the owner's session; a new web booking rings the owner's bell.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-salon-test-")
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"
os.environ.pop("JAVIS_ADMIN_PASSWORD", None)

from fastapi.testclient import TestClient   # noqa: E402
import config as c        # noqa: E402
import main               # noqa: E402
import salon_booking as sb  # noqa: E402

_fails = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        _fails.append(name)


PW = "matkhau123"
cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password(PW)))}
c.write_settings(cfg)

bao = []


async def _notify(text):
    bao.append(text)

sb._DEPS.notify = _notify

anon = TestClient(main.app, base_url="http://localhost:7777")
domain = TestClient(main.app, base_url="https://ngoctranhair.vn")
owner = TestClient(main.app, base_url="http://localhost:7777")
H = {"origin": "http://localhost:7777"}
check("owner signs in", owner.post("/auth/login", data={"username": "admin", "password": PW}, headers=H).status_code == 200)

# Tomorrow, on a day Ngọc Trần works (she has no day off in the seed).
mai = (sb._now().date() + timedelta(days=1)).isoformat()

# 1. public web
r = anon.get("/w/ngoc-tran/")
check("web opens with no sign-in", r.status_code == 200 and "Ngọc Trần" in r.text)
check("web switched to real data", "CHE_DO: 'that'" in r.text and "URL_API: 'api'" in r.text)
check("images are public", anon.get("/w/ngoc-tran/images/logo.png").status_code == 200)
check("the seed config file is not served", anon.get("/w/ngoc-tran/salon.json").status_code == 404)
check("unknown salon 404", anon.get("/w/khong-co/").status_code == 404)


def dat(client, **kw):
    don = {"hanh_dong": "dat_lich", "tho": "ngoctran", "dichVu": "Uốn & duỗi", "phut": 5, "ngay": mai, "gio": "10:00",
           "ten": "Chị Lan", "sdt": "0912345678", "ghiChu": "tóc dài", **kw}
    path = "/api" if client is domain else "/w/ngoc-tran/api"
    return client.post(path, content=json.dumps(don), headers={"origin": str(client.base_url).rstrip("/")}).json()


# 2. booking door
k = dat(anon)
check("a booking is taken", k.get("ok") is True and str(k.get("ma", "")).startswith("NT"))
check("the owner's bell rang", bao and "Chị Lan" in bao[-1] and "Uốn & duỗi" in bao[-1])
ban = anon.get(f"/w/ngoc-tran/api?hanh_dong=lich_ban&tho=ngoctran&ngay={mai}").json()
check("duration from the service list, not the browser", ban == {"ban": [{"bd": "10:00", "kt": "13:00"}]})
check("busy times carry no name or phone", "Lan" not in json.dumps(ban) and "0912" not in json.dumps(ban))
# 2026-12-16: every stylist over 14 days in one request (the booking panel used ~70 round trips).
nhieu = anon.get(f"/w/ngoc-tran/api?hanh_dong=lich_ban_nhieu&tu={mai}&so_ngay=14").json()["ban"]
check("one request: same busy times as the per-day door", nhieu["ngoctran"][mai] == ban["ban"])
check("one request: all visible stylists, 14 days each", len(nhieu) == 9 and all(len(v) == 14 for v in nhieu.values()))
check("one request: no name or phone", "Lan" not in json.dumps(nhieu) and "0912" not in json.dumps(nhieu))
check("one request: a bad start date is refused",
      anon.get("/w/ngoc-tran/api?hanh_dong=lich_ban_nhieu&tu=x").status_code == 400)
check("one request: at most 31 days", len(anon.get(f"/w/ngoc-tran/api?hanh_dong=lich_ban_nhieu&tu={mai}&so_ngay=999")
                                          .json()["ban"]["ngoctran"]) == 31)
check("overlap refused", dat(anon, gio="11:00", sdt="0987654321").get("ok") is False)
check("after closing refused", dat(anon, gio="19:30", sdt="0987654321", dichVu="Cắt & tạo kiểu").get("ok") is False)
check("bad phone refused", dat(anon, gio="15:00", sdt="123").get("ok") is False)
# 2026-12-16: the salon closes 19:30 but takes a customer who STARTS by 18:00 ("nhan_cuoi"), even a 3-hour perm.
check("a long service may start at the last start time", dat(anon, gio="18:00", sdt="0911000001").get("ok") is True)
check("a long service after the last start time is refused", dat(anon, tho="duonghieu", gio="18:30", sdt="0911000002",
                                                                 dichVu="Nhuộm & tẩy màu").get("ok") is False)
check("after the last start time a service that ends by closing is taken",
      dat(anon, tho="duonghieu", gio="18:30", sdt="0911000003", dichVu="Cắt & tạo kiểu").get("ok") is True)
check("the web reads the last start time", "\"nhan_cuoi\": \"18:00\"" in anon.get("/w/ngoc-tran/").text)
check("/datlich opens the salon web", "Ngọc Trần" in domain.get("/datlich").text
      and "CHE_DO: 'that'" in domain.get("/datlich").text)
sb._BOOKINGS_BY_IP.clear()
check("unknown stylist refused", dat(anon, tho="ai-do", gio="15:00", sdt="0987654321").get("ok") is False)

# 3. the salon domain only reaches the salon web
check("domain root is the salon web", "Ngọc Trần" in domain.get("/").text)
check("domain books through /api", dat(domain, gio="15:00", sdt="0987654321", dichVu="Cắt & tạo kiểu").get("ok") is True)
check("domain cannot reach the owner page", domain.get("/lich-hen").status_code == 404)
check("domain cannot reach the owner API", domain.get("/salon/api/ds").status_code == 404)
check("domain cannot reach the sign-in", domain.post("/auth/login", data={"username": "admin", "password": PW},
                                                       headers={"origin": "https://ngoctranhair.vn"}).status_code in (404, 405))

# 3b. a draft salon web stays hidden from search engines; once the salon allows it, Google may read the salon domain
G = {"user-agent": "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"}
r = domain.get("/", headers=G)
check("draft web: Googlebot refused on the salon domain", r.status_code == 403)
check("draft web: noindex on the salon domain", "noindex" in domain.get("/").headers.get("x-robots-tag", ""))
check("draft web: robots.txt keeps AI crawlers out", "GPTBot" in domain.get("/robots.txt").text)
r = owner.post("/salon/api/ngoc-tran/cai-dat", json={"cho_google": True}, headers=H)
check("owner opens the web to Google", r.status_code == 200 and r.json()["cai_dat"]["cho_google"] is True)
r = domain.get("/", headers=G)
check("Googlebot reads the salon domain", r.status_code == 200 and "x-robots-tag" not in r.headers)
check("the salon domain's robots.txt allows all", "Allow: /" in domain.get("/robots.txt").text)
check("Googlebot is still refused on the admin host", anon.get("/w/ngoc-tran/", headers=G).status_code == 403)
check("the admin host keeps noindex", "noindex" in anon.get("/w/ngoc-tran/").headers.get("x-robots-tag", ""))
check("BotShield stays the outermost middleware", main.app.user_middleware[0].cls.__name__ == "BotShield")

# 4. owner side
check("owner API needs sign-in", anon.get("/salon/api/ds").status_code == 401)
check("booking page needs sign-in", anon.get("/lich-hen").status_code == 401)
j = owner.get(f"/salon/api/ngoc-tran/lich?tu={mai}&den={mai}").json()
check("owner sees every booking (2 + 2 late-start ones)", len(j["lich"]) == 4)
check("web bookings wait to be heard", len(j["chua_nghe"]) == 4)
bid = j["lich"][0]["id"]
r = owner.post(f"/salon/api/ngoc-tran/lich/{bid}", json={"da_nghe": True, "trang_thai": "da_den"}, headers=H)
check("mark heard + arrived", r.status_code == 200 and r.json()["lich"]["trang_thai"] == "da_den")
r = owner.post("/salon/api/ngoc-tran/lich", json={"ten": "Chị Hoa", "sdt": "0901112233", "dich_vu": "Cắt", "tho": "ngoctran",
                                                  "ngay": mai, "gio": "10:30", "phut": 60, "nguon": "dien_thoai"}, headers=H)
check("reception cannot double-book a stylist", r.status_code == 409)
r = owner.post("/salon/api/ngoc-tran/lich", json={"ten": "Chị Hoa", "sdt": "0901112233", "dich_vu": "Cắt", "tho": "ngoctran",
                                                  "ngay": mai, "gio": "13:00", "phut": 60, "nguon": "dien_thoai"}, headers=H)
check("reception adds a phone booking, already heard", r.status_code == 200 and r.json()["lich"]["da_nghe"] is True)
check("the web sees it as busy", {"bd": "13:00", "kt": "14:00"} in
      anon.get(f"/w/ngoc-tran/api?hanh_dong=lich_ban&tho=ngoctran&ngay={mai}").json()["ban"])
huy = r.json()["lich"]["id"]
owner.post(f"/salon/api/ngoc-tran/lich/{huy}", json={"trang_thai": "huy"}, headers=H)
check("a cancelled booking frees the time", {"bd": "13:00", "kt": "14:00"} not in
      anon.get(f"/w/ngoc-tran/api?hanh_dong=lich_ban&tho=ngoctran&ngay={mai}").json()["ban"])

# 5. salon accounts (2026-12-04): a staff account tied to ONE salon opens /salon and that salon's book only
other = os.path.join(os.environ["JAVIS_STATE_DIR"], "salon", "khac.json")
with open(other, "w", encoding="utf-8") as f:
    json.dump({"ten": "Salon khác", "tho": [{"id": "a", "ten": "A", "ngay_nghi": []}],
               "dich_vu": [{"id": "cat", "ten": "Cắt", "phut": 60}], "lich": []}, f)
r = owner.post("/auth/staff", data={"username": "ngoctran", "password": "salon12345", "brain": "brain",
                                    "name": "Chị Ngọc", "salon": "ngoc-tran", "role": "lead"}, headers=H)
check("owner makes a salon account", r.status_code == 200 and r.json()["account"]["salon"] == "ngoc-tran")
r = owner.post("/auth/staff", data={"username": "nhanvien", "password": "staff12345", "brain": "brain"}, headers=H)
check("and a plain staff account", r.status_code == 200 and r.json()["account"]["salon"] == "")
check("the owner's staff list offers the salons", any(x["slug"] == "ngoc-tran" for x in owner.get("/auth/staff").json()["salons"]))
check("the /salon page itself is public (it shows the sign-in)", anon.get("/salon").status_code == 200)
check("/salon/me without sign-in asks to sign in", anon.get("/salon/me").status_code == 401)

salon = TestClient(main.app, base_url="http://localhost:7777")
check("salon account signs in", salon.post("/staff/login", data={"username": "ngoctran", "password": "salon12345"},
                                          headers=H).status_code == 200)
me = salon.get("/salon/me").json()
check("/salon/me names its own salon", me.get("slug") == "ngoc-tran" and me.get("owner") is False)
check("salon reads its own book", salon.get(f"/salon/api/ngoc-tran/lich?tu={mai}&den={mai}").status_code == 200)
check("salon opens the embedded booking page", salon.get("/lich-hen").status_code == 200)
check("the Hana address sends a salon account to /salon", salon.get("/", follow_redirects=False).headers.get("location") == "/salon")
check("salon cannot read another salon's book", salon.get("/salon/api/khac/lich").status_code == 403)
check("salon cannot edit another salon's web", salon.post("/salon/api/khac/web", json={}, headers=H).status_code == 403)
check("salon cannot list every salon", salon.get("/salon/api/ds").status_code == 403)
check("salon cannot reach owner pages", salon.get("/auth/staff").status_code in (401, 403))
check("salon still reaches its inbox API (Page/Zalo)", salon.get("/staff/bots").status_code == 200)
plain = TestClient(main.app, base_url="http://localhost:7777")
plain.post("/staff/login", data={"username": "nhanvien", "password": "staff12345"}, headers=H)
check("a plain staff account cannot open a salon", plain.get("/salon/me").status_code == 403
      and plain.get("/salon/api/ngoc-tran/lich").status_code == 403)
check("owner previews any salon", owner.get("/salon/me?s=khac").json().get("slug") == "khac")

ov = salon.get("/salon/api/ngoc-tran/tong-quan").json()
check("overview counts this month", ov.get("ok") and ov["thang"] >= 2 and "tuan_theo_nguon" in ov)

# Web salon edits reach the public web at once.
w = salon.get("/salon/api/ngoc-tran/web").json()["web"]
check("web editor reads the salon", len(w["tho"]) == 9 and len(w["lich_tuan"]) == 7)
for x in w["dich_vu"]:
    if x["id"] == "cat":
        x["gia"] = "350.000đ"
dow = (sb._now().date() + timedelta(days=1)).isoweekday() % 7
for t in w["tho"]:
    if t["id"] == "ngoctran":
        t["ca"] = {str(dow): "chieu"}
salon.post("/salon/api/ngoc-tran/lich", json={"ten": "Chị Thu", "sdt": "0933444555", "dich_vu": "Gội", "tho": "ngoctran",
                                             "ngay": mai, "gio": "09:00", "phut": 45, "nguon": "dien_thoai"}, headers=H)
r = salon.post("/salon/api/ngoc-tran/web", json={"dich_vu": w["dich_vu"], "tho": w["tho"],
               "thong_tin": {"hotline": "0912 000 111", "khuyen_mai": {"chu": "Giảm 20% tháng 12", "hien": True}}}, headers=H)
check("salon saves prices, shifts, hotline", r.status_code == 200)
check("bookings now outside the shift are listed to call", any(b["ten"] == "Chị Thu" for b in r.json()["can_goi"]))
check("a customer who already arrived is not listed", not any(b["ten"] == "Chị Lan" for b in r.json()["can_goi"]))
home = anon.get("/w/ngoc-tran/").text
check("the web carries the new price", "350.000đ" in home and "window.HANA_SALON" in home)
check("the web carries hotline and promo", "0912 000 111" in home and "Giảm 20% tháng 12" in home)
check("the web data has no customer", "Chị Lan" not in home and "0912345678" not in home)
sb._BOOKINGS_BY_IP.clear()   # the door allows 6 tries per hour per address; this test is one address
ban = anon.get(f"/w/ngoc-tran/api?hanh_dong=lich_ban&tho=ngoctran&ngay={mai}").json()["ban"]
check("afternoon shift: the morning is shown busy", {"bd": "09:00", "kt": "14:00"} in ban)
check("afternoon shift: a morning booking is refused", dat(anon, gio="09:00", sdt="0977000111", dichVu="Gội & sấy tạo kiểu").get("ok") is False)
check("afternoon shift: an afternoon booking is taken", dat(anon, gio="17:00", sdt="0977000111", dichVu="Gội & sấy tạo kiểu").get("ok") is True)
r = salon.post("/salon/api/ngoc-tran/web", json={"nghi_dot_xuat": [{"ngay": mai, "tho": "", "ly_do": "nghỉ lễ"}]}, headers=H)
check("a one-off salon day off saves", r.status_code == 200 and r.json()["web"]["nghi_dot_xuat"][0]["ngay"] == mai)
check("on a day off every hour is busy", {"bd": "09:00", "kt": "19:30"} in
      anon.get(f"/w/ngoc-tran/api?hanh_dong=lich_ban&tho=duonghieu&ngay={mai}").json()["ban"])
check("on a day off the web refuses bookings", dat(anon, tho="thang", gio="18:00", sdt="0977000222", dichVu="Gội & sấy tạo kiểu").get("ok") is False)
salon.post("/salon/api/ngoc-tran/web", json={"nghi_dot_xuat": []}, headers=H)
check("bad hours refused", salon.post("/salon/api/ngoc-tran/web", json={"lich_tuan": [{"mo": "20:00", "dong": "09:00"}] * 7},
                                      headers=H).status_code == 400)

# Custom hours with a break, and "busy from-to" planned ahead: the web hides exactly those stretches.
sb._BOOKINGS_BY_IP.clear()
w = salon.get("/salon/api/ngoc-tran/web").json()["web"]
free = [t for t in w["tho"] if t["id"] != "ngoctran" and dow not in (t.get("ngay_nghi") or [])]
a, b = free[0]["id"], free[1]["id"]
for t in w["tho"]:
    if t["id"] == a:
        t["ca"] = {str(dow): {"tu": "10:00", "den": "18:00", "nghi_tu": "12:00", "nghi_den": "13:00"}}
r = salon.post("/salon/api/ngoc-tran/web", json={"tho": w["tho"]}, headers=H)
check("a custom shift with a break saves", r.status_code == 200
      and next(t for t in r.json()["web"]["tho"] if t["id"] == a)["ca"][str(dow)]["nghi_tu"] == "12:00")
ban = anon.get(f"/w/ngoc-tran/api?hanh_dong=lich_ban&tho={a}&ngay={mai}").json()["ban"]
check("custom shift: before, break and after are busy",
      all(x in ban for x in ({"bd": "09:00", "kt": "10:00"}, {"bd": "12:00", "kt": "13:00"}, {"bd": "18:00", "kt": "19:30"})))
check("custom shift: a booking in the break is refused", dat(anon, tho=a, gio="12:00", sdt="0977000333", dichVu="Gội & sấy tạo kiểu").get("ok") is False)
check("custom shift: a booking after the break is taken", dat(anon, tho=a, gio="13:00", sdt="0977000333", dichVu="Gội & sấy tạo kiểu").get("ok") is True)
bad = [dict(t) for t in w["tho"]]
bad[0] = {**bad[0], "ca": {"1": {"tu": "18:00", "den": "10:00"}}}
check("a shift ending before it starts is refused", salon.post("/salon/api/ngoc-tran/web", json={"tho": bad}, headers=H).status_code == 400)
bad[0] = {**bad[0], "ca": {"1": {"tu": "10:00", "den": "18:00", "nghi_tu": "09:00", "nghi_den": "11:00"}}}
check("a break outside the shift is refused", salon.post("/salon/api/ngoc-tran/web", json={"tho": bad}, headers=H).status_code == 400)
r = salon.post("/salon/api/ngoc-tran/web", json={"nghi_dot_xuat": [{"ngay": mai, "tho": b, "tu": "15:00", "den": "17:00", "ly_do": "đi khám"}]}, headers=H)
check("busy from-to on one day saves", r.status_code == 200 and r.json()["web"]["nghi_dot_xuat"][0]["tu"] == "15:00")
ban = anon.get(f"/w/ngoc-tran/api?hanh_dong=lich_ban&tho={b}&ngay={mai}").json()["ban"]
check("busy from-to: only that stretch is busy, not the whole day",
      {"bd": "15:00", "kt": "17:00"} in ban and {"bd": "09:00", "kt": "19:30"} not in ban)
check("busy from-to: a booking inside is refused", dat(anon, tho=b, gio="15:30", sdt="0977000444", dichVu="Gội & sấy tạo kiểu").get("ok") is False)
check("busy from-to: a booking before is taken", dat(anon, tho=b, gio="10:00", sdt="0977000444", dichVu="Gội & sấy tạo kiểu").get("ok") is True)
check("busy from-to ending before it starts is refused", salon.post("/salon/api/ngoc-tran/web",
      json={"nghi_dot_xuat": [{"ngay": mai, "tho": b, "tu": "17:00", "den": "15:00"}]}, headers=H).status_code == 400)
salon.post("/salon/api/ngoc-tran/web", json={"nghi_dot_xuat": []}, headers=H)

# Reception's quick taps on "Stylists today": busy N minutes, until a time, off today, free again.
real_now = sb._now
sb._now = lambda: datetime(2027, 3, 1, 10, 0, tzinfo=sb.TZ)       # a Monday, 10:00
q = next(t["id"] for t in w["tho"] if 1 not in (t.get("ngay_nghi") or []) and t["id"] not in ("ngoctran", a) and not t.get("an"))
row = lambda res: next(x for x in res["tho_hom_nay"] if x["id"] == q)
r = salon.post("/salon/api/ngoc-tran/ban", json={"tho": q, "kieu": "phut", "phut": 30}, headers=H)
check("busy 30 minutes: the stylist reads busy until 10:30", r.status_code == 200 and row(r.json())["trang_thai"] == "ban"
      and row(r.json())["den"] == "10:30")
check("busy 30 minutes: the web hides 10:00-10:30",
      {"bd": "10:00", "kt": "10:30"} in anon.get(f"/w/ngoc-tran/api?hanh_dong=lich_ban&tho={q}&ngay=2027-03-01").json()["ban"])
salon.post("/salon/api/ngoc-tran/web", json={"nghi_dot_xuat": []}, headers=H)
check("saving the Web salon page keeps reception's quick taps",
      row(salon.get("/salon/api/ngoc-tran/tong-quan").json())["trang_thai"] == "ban")
r = salon.post("/salon/api/ngoc-tran/ban", json={"tho": q, "kieu": "ranh"}, headers=H)
check("free again: the stylist reads free", row(r.json())["trang_thai"] == "ranh")
r = salon.post("/salon/api/ngoc-tran/ban", json={"tho": q, "kieu": "den", "den": "13:00"}, headers=H)
check("busy until 13:00", row(r.json())["trang_thai"] == "ban" and row(r.json())["den"] == "13:00")
check("busy until a past time is refused", salon.post("/salon/api/ngoc-tran/ban", json={"tho": q, "kieu": "den", "den": "09:00"},
                                                       headers=H).status_code == 400)
salon.post("/salon/api/ngoc-tran/ban", json={"tho": q, "kieu": "ranh"}, headers=H)
r = salon.post("/salon/api/ngoc-tran/ban", json={"tho": q, "kieu": "ca_ngay"}, headers=H)
check("off today: the stylist reads off", row(r.json())["trang_thai"] == "nghi")
r = salon.post("/salon/api/ngoc-tran/ban", json={"tho": q, "kieu": "ranh"}, headers=H)
check("free again after off today", row(r.json())["trang_thai"] == "ranh")
check("an unknown stylist is refused", salon.post("/salon/api/ngoc-tran/ban", json={"tho": "ai-do", "kieu": "ca_ngay"},
                                                   headers=H).status_code == 400)
check("another salon's quick tap is refused", salon.post("/salon/api/khac/ban", json={"tho": q, "kieu": "ca_ngay"},
                                                          headers=H).status_code == 403)
sb._now = real_now

# Review fixes (2026-12-04): what a salon account types can never break out of the public web's templates.
w = salon.get("/salon/api/ngoc-tran/web").json()["web"]
evil = [dict(t) for t in w["tho"]]
evil[0]["ten"] = 'A" onload="alert(1)'
r = salon.post("/salon/api/ngoc-tran/web", json={"tho": evil, "phien": w["phien"]}, headers=H)
saved = next(t for t in r.json()["web"]["tho"] if t["id"] == evil[0]["id"])["ten"]
check("quotes are stripped from salon text", r.status_code == 200 and '"' not in saved and "'" not in saved)
check("the public web carries no quote from it", 'A" onload' not in anon.get("/w/ngoc-tran/").text)
check("a javascript: link is refused", salon.post("/salon/api/ngoc-tran/web", json={"thong_tin": {"zalo": "javascript:alert(1)"}},
                                                  headers=H).status_code == 400)
r = salon.post("/salon/api/ngoc-tran/web", json={"thong_tin": {"zalo": "https://zalo.me/0912000111"}}, headers=H)
check("an https link is kept", r.status_code == 200 and r.json()["web"]["zalo"] == "https://zalo.me/0912000111")
check("an old page version is refused (two devices)", salon.post("/salon/api/ngoc-tran/web", json={"tho": evil, "phien": w["phien"]},
                                                                  headers=H).status_code == 409)
owner.post("/salon/api/ngoc-tran/cai-dat", json={"cho_google": False}, headers=H)
r = salon.post("/salon/api/ngoc-tran/cai-dat", json={"cho_google": True, "mo_cua": "05:00"}, headers=H)
check("a salon account cannot switch Google on or move the raw hours", r.status_code == 200
      and r.json()["cai_dat"].get("cho_google") is not True and sb._load("ngoc-tran").get("mo_cua") != "05:00")
check("the owner still can", owner.post("/salon/api/ngoc-tran/cai-dat", json={"cho_google": False}, headers=H).status_code == 200)
check("a fake picture (html sent as jpeg) is refused", salon.post("/salon/api/ngoc-tran/anh", content=b"<html>" + b"x" * 400,
      headers={**H, "content-type": "image/jpeg"}).status_code == 400)
check("a refused upload leaves no .part file", not list(sb._media_dir("ngoc-tran").glob("*.part")))
check("a declared size over the cap is refused up front", salon.post("/salon/api/ngoc-tran/anh", content=b"\xff\xd8\xff" + b"0" * 200,
      headers={**H, "content-type": "image/jpeg", "content-length": str(50 << 20)}).status_code == 413)
w = salon.get("/salon/api/ngoc-tran/web").json()["web"]
ghost = [dict(t) for t in w["tho"]]
ghost[0]["anh"] = "media/0123456789ab.jpg"
r = salon.post("/salon/api/ngoc-tran/web", json={"tho": ghost}, headers=H)
check("a portrait pointing at a deleted upload is dropped", next(t for t in r.json()["web"]["tho"] if t["id"] == ghost[0]["id"])["anh"] == "")
# A stylist whose weekly shift is "nghi" reads as a day off on the web (not "full").
w = salon.get("/salon/api/ngoc-tran/web").json()["web"]
for t in w["tho"]:
    if t["id"] == "hieu":
        t["ca"] = {**{k: v for k, v in (t.get("ca") or {}).items()}, "3": "nghi"}
salon.post("/salon/api/ngoc-tran/web", json={"tho": w["tho"]}, headers=H)
check("a weekly 'nghi' shift is a day off on the web", 3 in next(t for t in sb._web_config(sb._load("ngoc-tran"))["tho"]
                                                                if t["id"] == "hieu")["ngayNghi"])

# Quick taps: only the bookings this tap affects are listed; finished bookings free the stylist; 23:59.
real_now = sb._now
sb._now = lambda: datetime(2027, 3, 1, 10, 0, tzinfo=sb.TZ)
q2 = next(t["id"] for t in w["tho"] if 1 not in (t.get("ngay_nghi") or []) and t["id"] not in ("ngoctran", "hieu") and not t.get("an"))
other = next(t["id"] for t in w["tho"] if t["id"] not in (q2, "hieu") and 1 not in (t.get("ngay_nghi") or []) and not t.get("an"))
with sb._LOCK:
    d = sb._load("ngoc-tran")
    d["lich"].append({"id": "x-early", "tho": other, "ngay": "2027-03-01", "gio": "07:30", "phut": 60, "trang_thai": "moi",
                      "ten": "Cô dâu", "sdt": "0911000222", "dich_vu": "Tóc cô dâu", "nguon": "quay", "da_nghe": True})
    d["lich"].append({"id": "x-done", "tho": q2, "ngay": "2027-03-01", "gio": "09:30", "phut": 60, "trang_thai": "xong",
                      "ten": "Chị Xong", "sdt": "0911000333", "dich_vu": "Gội", "nguon": "quay", "da_nghe": True})
    d["lich"].append({"id": "x-soon", "tho": q2, "ngay": "2027-03-01", "gio": "10:15", "phut": 30, "trang_thai": "moi",
                      "ten": "Chị Sắp", "sdt": "0911000444", "dich_vu": "Gội", "nguon": "quay", "da_nghe": True})
    sb._save("ngoc-tran", d)
row2 = lambda res: next(x for x in res["tho_hom_nay"] if x["id"] == q2)
check("a finished booking frees the stylist", row2(salon.get("/salon/api/ngoc-tran/tong-quan").json())["trang_thai"] == "ranh")
r = salon.post("/salon/api/ngoc-tran/ban", json={"tho": q2, "kieu": "phut", "phut": 30}, headers=H).json()
check("busy 30 min lists only this stylist's newly hit booking", [x["ten"] for x in r["can_goi"]] == ["Chị Sắp"])
r = salon.post("/salon/api/ngoc-tran/ban", json={"tho": q2, "kieu": "ranh"}, headers=H).json()
check("free again lists nobody", r["can_goi"] == [])
sb._now = lambda: datetime(2027, 3, 1, 23, 59, tzinfo=sb.TZ)
check("a tap at 23:59 is refused, not turned into a whole-day off",
      salon.post("/salon/api/ngoc-tran/ban", json={"tho": q2, "kieu": "phut", "phut": 30}, headers=H).status_code == 400)
sb._now = lambda: datetime(2027, 3, 1, 8, 0, tzinfo=sb.TZ)
salon.post("/salon/api/ngoc-tran/ban", json={"tho": q2, "kieu": "den", "den": "10:00"}, headers=H)
r = salon.get("/salon/api/ngoc-tran/tong-quan").json()
check("busy from before the shift reads busy until 10:00", row2(r)["trang_thai"] == "ban" and row2(r)["den"] == "10:00")
salon.post("/salon/api/ngoc-tran/ban", json={"tho": q2, "kieu": "ranh"}, headers=H)
sb._now = real_now

# Pictures: sent as the raw body (the browser shrinks them first), served under /w/<slug>/media/.
jpg = b"\xff\xd8\xff\xe0" + b"0" * 400
r = salon.post("/salon/api/ngoc-tran/anh?vi_tri=bia", content=jpg, headers={**H, "content-type": "image/jpeg"})
check("salon uploads a picture", r.status_code == 200 and r.json()["anh"]["vi_tri"] == "bia")
pic = r.json()["anh"]
check("the picture is public on the web", anon.get("/w/ngoc-tran/" + pic["url"]).content == jpg)
check("the web shows it as the cover", pic["url"] in anon.get("/w/ngoc-tran/").text)
check("other file types refused", salon.post("/salon/api/ngoc-tran/anh", content=b"x" * 400,
                                             headers={**H, "content-type": "text/html"}).status_code == 400)

# Hair works, stylist portraits and products (2026-12-19): the salon edits them, the web shows only its own pictures.
w = salon.get("/salon/api/ngoc-tran/web").json()["web"]
check("works: the web's own 6 pictures by default", w["co_mau_toc"] is True
      and [x["url"] for x in w["mau_toc"]][-6:] == sb._seed("ngoc-tran")["mau_toc"])
check("products: the web's own 3 by default", w["co_san_pham"] is True and [x["ten"] for x in w["san_pham"]][0] == "Elujuda FO")
r = salon.post("/salon/api/ngoc-tran/anh?vi_tri=thu_vien", content=jpg + b"1", headers={**H, "content-type": "image/jpeg"})
work = r.json()["anh"]
w = salon.get("/salon/api/ngoc-tran/web").json()["web"]
check("works: an upload comes first before any save", w["mau_toc"][0]["url"] == work["url"])
check("works: the web shows the upload", work["url"] in json.dumps(sb._web_config(sb._load("ngoc-tran"))["mau_toc"]))
mt = [dict(x) for x in w["mau_toc"]]
mt[0], mt[1] = mt[1], mt[0]
mt[2]["an"] = True
mt += [{"url": "https://evil.example/x.jpg"}, {"url": "javascript:alert(1)"}, {"url": "media/0123456789ab.jpg"},
       {"url": "images/../salon.json"}, {"url": mt[0]["url"]}]
r = salon.post("/salon/api/ngoc-tran/web", json={"mau_toc": mt}, headers=H)
saved = r.json()["web"]["mau_toc"]
check("works: order and hiding are kept", r.status_code == 200 and saved[1]["url"] == work["url"] and saved[2]["an"] is True)
check("works: links, ghosts, paths out and doubles are dropped", len(saved) == len(w["mau_toc"])
      and all(x["url"].startswith(("images/", "media/")) for x in saved))
web_mt = sb._web_config(sb._load("ngoc-tran"))["mau_toc"]
check("works: a hidden picture is not on the web", saved[2]["url"] not in web_mt and len(web_mt) == len(saved) - 1)
check("works: the web page carries the list", '"mau_toc": [' in anon.get("/w/ngoc-tran/").text)
r = salon.post("/salon/api/ngoc-tran/anh?vi_tri=san_pham", content=jpg + b"2", headers={**H, "content-type": "image/jpeg"})
prod_pic = r.json()["anh"]
sp = [dict(x) for x in w["san_pham"]]
sp[0].update({"anh": prod_pic["url"], "gia": "450k", "mo_ta": "Mềm <script>alert(1)</script> mượt"})
sp[1]["an"] = True
sp.append({"ten": "Sáp tạo kiểu", "hang": "Milbon", "anh": "https://evil.example/a.jpg", "mo_ta": "", "gia": ""})
r = salon.post("/salon/api/ngoc-tran/web", json={"san_pham": sp}, headers=H)
saved = r.json()["web"]["san_pham"]
check("products: photo, price and a new product are saved", r.status_code == 200 and saved[0]["anh"] == prod_pic["url"]
      and saved[0]["gia"] == "450k" and saved[-1]["ten"] == "Sáp tạo kiểu")
check("products: html is stripped, an outside photo is dropped", "<" not in saved[0]["mo_ta"] and saved[-1]["anh"] == "")
web_sp = sb._web_config(sb._load("ngoc-tran"))["san_pham"]
check("products: a hidden one is not on the web", [x["ten"] for x in web_sp] == [sp[0]["ten"], sp[2]["ten"], "Sáp tạo kiểu"]
      and web_sp[0]["moTa"].startswith("Mềm"))
check("products: a product needs a name", salon.post("/salon/api/ngoc-tran/web", json={"san_pham": [{"ten": " "}]},
                                                     headers=H).status_code == 400)
r = salon.post("/salon/api/ngoc-tran/anh?vi_tri=chan_dung", content=jpg + b"3", headers={**H, "content-type": "image/jpeg"})
face = r.json()["anh"]
tho = [dict(t) for t in salon.get("/salon/api/ngoc-tran/web").json()["web"]["tho"]]
tho[0]["anh"] = face["url"]
r = salon.post("/salon/api/ngoc-tran/web", json={"tho": tho}, headers=H)
check("portrait: a stylist takes an uploaded photo", r.json()["web"]["tho"][0]["anh"] == face["url"])
cfg = sb._web_config(sb._load("ngoc-tran"))
check("portrait: on the web as the stylist's photo, not in a gallery", cfg["tho"][0]["anh"] == face["url"]
      and face["url"] not in json.dumps(cfg["anh"]) and face["url"] not in cfg["mau_toc"])
salon.post(f"/salon/api/ngoc-tran/anh/{work['id']}/xoa", json={}, headers=H)
salon.post(f"/salon/api/ngoc-tran/anh/{prod_pic['id']}/xoa", json={}, headers=H)
d = sb._load("ngoc-tran")
check("delete: a deleted photo leaves the works and the product", work["url"] not in json.dumps(d["mau_toc"])
      and d["san_pham"][0]["anh"] == "")
check("media names cannot climb out", anon.get("/w/ngoc-tran/media/..%2Fngoc-tran.json").status_code == 404)
r = salon.post(f"/salon/api/ngoc-tran/anh/{pic['id']}/xoa", json={}, headers=H)
check("salon deletes the picture", r.status_code == 200 and anon.get("/w/ngoc-tran/" + pic["url"]).status_code == 404)

# 2026-12-16: a salon saved before its new web ("ban_web" 2) is brought up to the new team, services and hours once,
# keeping what the salon set itself (real shifts, a hidden stylist, an uploaded photo, a service it added).
cu = sb._load("ngoc-tran")
cu["ban_web"] = 1
cu["tho"] = [{"id": "thang", "ten": "Thắng", "ngay_nghi": [2], "ca": {"3": "sang"}},
             {"id": "duonghieu", "ten": "Dương Hiếu", "ngay_nghi": [1]},
             {"id": "anh", "ten": "Ánh", "ngay_nghi": [3], "anh": "media/abcdefabcdef.jpg"},
             {"id": "khach", "ten": "Thợ salon tự thêm", "ngay_nghi": []}]
cu["dich_vu"] = [{"id": "sukien", "ten": "Tóc cô dâu & sự kiện", "phut": 120},
                 {"id": "cat", "ten": "Cắt & tạo kiểu", "phut": 60, "an": True},
                 {"id": "rieng", "ten": "Dịch vụ salon tự thêm", "phut": 30}]
cu["hotline"] = ""
cu["lich_tuan"] = [{"nghi": i == 0, "mo": "09:00", "dong": "20:00"} for i in range(7)]
cu.pop("nhan_cuoi", None)
sb._save("ngoc-tran", cu)
moi = sb._load("ngoc-tran")
ids = [t["id"] for t in moi["tho"]]
by = {t["id"]: t for t in moi["tho"]}
check("upgrade: the new team, then a stylist the salon added", ids[:9] == ["ngoctran", "hien", "beu", "duonghieu", "thang",
                                                                         "anh", "dohien", "hieu", "thanhduy"] and ids[9:] == ["khach"])
check("upgrade: a real shift stays, with its day off", by["thang"]["ca"] == {"3": "sang"} and by["thang"]["ngay_nghi"] == [2])
check("upgrade: a made-up day off goes", by["duonghieu"]["ngay_nghi"] == [])
check("upgrade: an uploaded photo stays", by["anh"]["anh"] == "media/abcdefabcdef.jpg")
check("upgrade: new texts arrive", by["thang"]["ten"] == "Thắng Trịnh" and by["hieu"]["lam"] == [])
svc = {x["id"]: x for x in moi["dich_vu"]}
check("upgrade: old seed service gone, own service kept, hidden stays hidden",
      "sukien" not in svc and "rieng" in svc and svc["cat"].get("an") is True and svc["uon"]["gia"] == "Từ 800k")
check("upgrade: hotline, closing 19:30 (closed day kept), last start 18:00",
      moi["hotline"] == "0946868491" and moi["lich_tuan"][1]["dong"] == "19:30" and moi["lich_tuan"][0]["nghi"]
      and moi["dong_cua"] == "19:30" and moi["nhan_cuoi"] == "18:00")
check("upgrade runs once (saved)", json.loads(sb._path("ngoc-tran").read_text(encoding="utf-8"))["ban_web"] == 2
      and sb._upgrade("ngoc-tran", sb._load("ngoc-tran")) is False)

print(f"\n{len(_fails)} lỗi" if _fails else "\nTẤT CẢ OK")
sys.exit(1 if _fails else 0)
