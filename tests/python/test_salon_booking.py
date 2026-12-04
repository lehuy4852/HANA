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
from datetime import timedelta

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
    don = {"hanh_dong": "dat_lich", "tho": "ngoctran", "dichVu": "Uốn tóc", "phut": 5, "ngay": mai, "gio": "10:00",
           "ten": "Chị Lan", "sdt": "0912345678", "ghiChu": "tóc dài", **kw}
    path = "/api" if client is domain else "/w/ngoc-tran/api"
    return client.post(path, content=json.dumps(don), headers={"origin": str(client.base_url).rstrip("/")}).json()


# 2. booking door
k = dat(anon)
check("a booking is taken", k.get("ok") is True and str(k.get("ma", "")).startswith("NT"))
check("the owner's bell rang", bao and "Chị Lan" in bao[-1] and "Uốn tóc" in bao[-1])
ban = anon.get(f"/w/ngoc-tran/api?hanh_dong=lich_ban&tho=ngoctran&ngay={mai}").json()
check("duration from the service list, not the browser", ban == {"ban": [{"bd": "10:00", "kt": "13:00"}]})
check("busy times carry no name or phone", "Lan" not in json.dumps(ban) and "0912" not in json.dumps(ban))
check("overlap refused", dat(anon, gio="11:00", sdt="0987654321").get("ok") is False)
check("after closing refused", dat(anon, gio="19:30", sdt="0987654321", dichVu="Cắt & tạo kiểu").get("ok") is False)
check("bad phone refused", dat(anon, gio="15:00", sdt="123").get("ok") is False)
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
check("owner sees both bookings", len(j["lich"]) == 2)
check("web bookings wait to be heard", len(j["chua_nghe"]) == 2)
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

print(f"\n{len(_fails)} lỗi" if _fails else "\nTẤT CẢ OK")
sys.exit(1 if _fails else 0)
