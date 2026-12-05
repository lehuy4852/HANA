"""Salon account batch 2 (2026-12-05, salon_care.py): customers, customer care, Zalo send lists, Page posts, report.

    python tests/run.py salon_care      (no network)

Pins:
1. customers group by phone; visits, last visit, usual service, estimated spend; the salon's own notes are kept;
2. the care list builds itself (remind tomorrow, thank yesterday, re-book a no-show, invite back, birthday) and an item
   marked sent leaves it; templates are editable;
3. a Zalo send list fills {ten} per customer and remembers who was sent;
4. the report counts bookings, arrivals, no-shows and revenue from the price list;
5. only Hana's owner picks the salon's Page; a salon account posts to that Page only (Graph API stubbed);
6. another salon's account reaches none of it.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import sys
import tempfile
from datetime import timedelta

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-salon-care-test-")
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"
os.environ.pop("JAVIS_ADMIN_PASSWORD", None)

from fastapi.testclient import TestClient   # noqa: E402
import config as c        # noqa: E402
import main               # noqa: E402
import salon_booking as sb  # noqa: E402
import salon_care as sc     # noqa: E402
import channel_accounts     # noqa: E402

_fails = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        _fails.append(name)


PW = "matkhau123"
cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password(PW)))}
c.write_settings(cfg)

owner = TestClient(main.app, base_url="http://localhost:7777")
H = {"origin": "http://localhost:7777"}
check("owner signs in", owner.post("/auth/login", data={"username": "admin", "password": PW}, headers=H).status_code == 200)

# price parsing
check("price 350k", sc.price("350k") == 350000)
check("price 350.000đ", sc.price("350.000đ") == 350000)
check("price Từ 1tr2", sc.price("Từ 1tr2") == 1200000)
check("price 1,5 triệu", sc.price("1,5 triệu") == 1500000)
check("price empty", sc.price("Giá tại salon") == 0)

# A book with known history.
today = sb._now().date()
D = lambda n: (today + timedelta(days=n)).isoformat()  # noqa: E731
d = sb._load("ngoc-tran")
svc = d["dich_vu"][0]
svc["gia"] = "300k"
sty = d["tho"][0]["id"]


def bk(i, day, phone, name, st="moi", gio="10:00"):
    return {"id": f"b{i}", "ma": f"NT{i:06d}", "tho": sty, "dich_vu": svc["ten"], "phut": 60, "ngay": day, "gio": gio,
            "ten": name, "sdt": phone, "ghi_chu": "", "nguon": "web" if i % 2 else "quay", "trang_thai": st,
            "da_nghe": True, "tao_luc": 0, "cap_nhat": 0}


d["lich"] = [
    bk(1, D(-100), "0911111111", "Chị Lan", "xong"), bk(2, D(-80), "0911111111", "Chị Lan", "xong"),
    bk(3, D(-60), "0911111111", "Chị Lan", "xong"),                                  # regular, 60 days gone
    bk(4, D(-1), "0922222222", "Chị Hoa", "da_den"),                                 # thank today
    bk(5, D(1), "0933333333", "Chị Mai"),                                            # remind today
    bk(6, D(-2), "0944444444", "Chị Đào", "khong_den"),                              # re-book
    bk(7, D(-10), "", "Khách lẻ", "xong"),                                           # no phone
    bk(8, D(-5), "0955555555", "Chị Huệ", "huy"),
    bk(9, D(-1), "0922222222", "Chị Hoa", "xong", gio="14:00"),                      # second service, same day
]
sb._save("ngoc-tran", d)

# 1. customers
j = owner.get("/salon/api/ngoc-tran/khach").json()
by = {x["key"]: x for x in j["khach"]}
lan = by.get("0911111111", {})
check("one card per phone", len([k for k in by if k == "0911111111"]) == 1 and lan.get("lan_den") == 3)
check("regular customer tagged", "quen" in lan.get("nhom", []) and "lau_chua_quay" in lan.get("nhom", []))
check("estimated spend from the price list", lan.get("chi_tieu") == 900000)
check("no-phone booking groups by name", "ten:khách lẻ" in by)
r = owner.post("/salon/api/ngoc-tran/khach/ho-so", json={"key": "0911111111", "ghi_chu": "dị ứng thuốc nhuộm",
                                                         "sinh_nhat": f"{today.day}/{today.month}", "nhan": ["VIP"]}, headers=H)
check("salon saves a note + birthday", r.status_code == 200)
check("bad birthday refused", owner.post("/salon/api/ngoc-tran/khach/ho-so", json={"key": "0911111111", "sinh_nhat": "45/2"},
                                         headers=H).status_code == 400)
lan = {x["key"]: x for x in owner.get("/salon/api/ngoc-tran/khach").json()["khach"]}["0911111111"]
check("note kept", lan["ghi_chu"] == "dị ứng thuốc nhuộm" and lan["nhan"] == ["VIP"])
h = owner.get("/salon/api/ngoc-tran/khach/lich-su?key=0911111111").json()["lich"]
check("history newest first", len(h) == 3 and h[0]["ngay"] == D(-60))

# 2. care list
care = owner.get("/salon/api/ngoc-tran/cham-khach").json()
kinds = {x["loai"]: x for x in care["viec"]}
check("remind tomorrow", "nhac_lich" in kinds and "Chị Mai" in kinds["nhac_lich"]["tin"] and "ngày mai" in kinds["nhac_lich"]["tin"])
check("thank yesterday", kinds.get("cam_on", {}).get("ten") == "Chị Hoa")
check("one thank-you per customer", sum(1 for x in care["viec"] if x["loai"] == "cam_on") == 1)
check("re-book a no-show", kinds.get("khong_den", {}).get("ten") == "Chị Đào")
check("invite back after 45 days", kinds.get("quay_lai", {}).get("ten") == "Chị Lan")
check("birthday wish", kinds.get("sinh_nhat", {}).get("ten") == "Chị Lan")
check("no-phone customer not in the list", all(x["sdt"] for x in care["viec"]))
r = owner.post("/salon/api/ngoc-tran/cham-khach/danh-dau", json={"id": kinds["cam_on"]["id"], "kieu": "gui"}, headers=H)
care2 = owner.get("/salon/api/ngoc-tran/cham-khach").json()
check("a sent item leaves the list", r.status_code == 200 and all(x["loai"] != "cam_on" for x in care2["viec"])
      and care2["da_gui_hom_nay"] == 1)
r = owner.post("/salon/api/ngoc-tran/cham-khach/cai-dat", json={"nhac_lich": {"bat": False}, "quay_lai": {"so_ngay": 90}}, headers=H)
care3 = owner.get("/salon/api/ngoc-tran/cham-khach").json()
check("rules switch off / change days", r.status_code == 200 and not any(x["loai"] in ("nhac_lich", "quay_lai") for x in care3["viec"]))
check("empty template refused", owner.post("/salon/api/ngoc-tran/cham-khach/cai-dat", json={"cam_on": {"mau": " "}},
                                           headers=H).status_code == 400)

# 3. Zalo send list
r = owner.post("/salon/api/ngoc-tran/dot-gui", json={"ten": "Ưu đãi", "nhom": "tat_ca", "tin": "Chào {ten}, {salon} giảm 20%"}, headers=H)
check("send list made", r.status_code == 200 and r.json()["dot"]["tong"] == 5)
lid = r.json()["dot"]["id"]
full = owner.get(f"/salon/api/ngoc-tran/dot-gui/{lid}").json()
check("{ten} filled per customer", any(p["tin"].startswith("Chào Chị Lan,") for p in full["nguoi"]))
owner.post(f"/salon/api/ngoc-tran/dot-gui/{lid}/gui", json={"key": "0911111111"}, headers=H)
check("sent remembered", owner.get("/salon/api/ngoc-tran/dot-gui").json()["dot"][0]["da_gui"] == 1)
check("empty group refused", owner.post("/salon/api/ngoc-tran/dot-gui", json={"nhom": "nhan:khong-co", "tin": "x"},
                                        headers=H).status_code == 400)

# 4. report
rep = owner.get(f"/salon/api/ngoc-tran/bao-cao?tu={D(-30)}&den={D(5)}").json()
check("report counts", rep["lich"] == 5 and rep["den"] == 3 and rep["khong_den"] == 1 and rep["huy"] == 1)
check("report revenue", rep["doanh_thu"] == 900000)
check("report new customers", rep["khach_moi"] == 2)

# 5. Page posts
aid, _ = channel_accounts.create_account({"channel": "messenger", "token": "123456 PAGETOKEN secret", "external_id": "123456",
                                          "label": "Ngọc Trần Page", "brain": "/brains/NGỌC TRẦN HAIR"})
other_aid, _ = channel_accounts.create_account({"channel": "messenger", "token": "999 T2 s", "external_id": "999",
                                                "label": "Page riêng của chủ", "brain": "/brains/LÊ HUY"})
r = owner.post("/auth/staff", data={"username": "ngoctran", "password": "salon12345", "brain": "brain",
                                    "name": "Chị Ngọc", "salon": "ngoc-tran", "role": "lead"}, headers=H)
salon = TestClient(main.app, base_url="http://localhost:7777")
salon.post("/staff/login", data={"username": "ngoctran", "password": "salon12345"}, headers=H)
t = salon.get("/salon/api/ngoc-tran/trang").json()
check("salon sees no Page before the owner picks", t["trang"] == [] and "tat_ca" not in t)
check("salon cannot pick its Page", salon.post("/salon/api/ngoc-tran/trang", json={"ids": [aid]}, headers=H).status_code == 403)
r = owner.post("/salon/api/ngoc-tran/trang", json={"ids": [aid]}, headers=H)
check("owner picks the salon's Page", r.status_code == 200 and [p["id"] for p in r.json()["trang"]] == [aid])

calls = []


async def fake_graph(path, data, files=None):
    calls.append((path, dict(data), bool(files)))
    return {"id": "123456_777" if path.endswith("/feed") else "photo1"}

sc.graph_post = fake_graph
jpg = b"\xff\xd8\xff\xe0" + b"0" * 400
pic = salon.post("/salon/api/ngoc-tran/anh?vi_tri=bai_dang", content=jpg, headers={**H, "content-type": "image/jpeg"}).json()["anh"]
check("post photo kept off the web", pic["url"] not in TestClient(main.app).get("/w/ngoc-tran/").text)
r = salon.post("/salon/api/ngoc-tran/dang-bai", json={"trang": aid, "noi_dung": "Ưu đãi tháng 12", "anh": [pic["url"]]}, headers=H)
check("salon posts to its Page", r.status_code == 200 and r.json()["bai"]["trang_thai"] == "da_dang")
check("photo uploaded then attached", calls[0][0] == "123456/photos" and calls[0][2]
      and calls[1][0] == "123456/feed" and "attached_media[0]" in calls[1][1] and calls[1][1]["access_token"] == "PAGETOKEN")
check("salon cannot post to another Page", salon.post("/salon/api/ngoc-tran/dang-bai", json={"trang": other_aid, "noi_dung": "x"},
                                                      headers=H).status_code == 400)
check("schedule too soon refused", salon.post("/salon/api/ngoc-tran/dang-bai",
                                              json={"trang": aid, "noi_dung": "x", "hen_luc": sb._now().strftime("%Y-%m-%dT%H:%M")},
                                              headers=H).status_code == 400)
later = (sb._now() + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M")
r = salon.post("/salon/api/ngoc-tran/dang-bai", json={"trang": aid, "noi_dung": "Hẹn giờ", "hen_luc": later}, headers=H)
check("scheduled post", r.status_code == 200 and r.json()["bai"]["trang_thai"] == "da_hen" and calls[-1][1]["published"] == "false")


async def broken_graph(path, data, files=None):
    raise RuntimeError("Page chưa cho Hana đăng bài.")

sc.graph_post = broken_graph
r = salon.post("/salon/api/ngoc-tran/dang-bai", json={"trang": aid, "noi_dung": "x"}, headers=H)
check("a Facebook refusal is shown and logged", r.status_code == 502 and "chưa cho" in r.json()["error"]
      and salon.get("/salon/api/ngoc-tran/trang").json()["bai"][0]["trang_thai"] == "loi")

# 6. another salon's account
other = os.path.join(os.environ["JAVIS_STATE_DIR"], "salon", "khac.json")
with open(other, "w", encoding="utf-8") as f:
    json.dump({"ten": "Salon khác", "tho": [{"id": "a", "ten": "A", "ngay_nghi": []}],
               "dich_vu": [{"id": "cat", "ten": "Cắt", "phut": 60}], "lich": []}, f)
owner.post("/auth/staff", data={"username": "khac", "password": "salon12345", "brain": "brain", "salon": "khac"}, headers=H)
k = TestClient(main.app, base_url="http://localhost:7777")
k.post("/staff/login", data={"username": "khac", "password": "salon12345"}, headers=H)
for path in ("khach", "cham-khach", "dot-gui", "bao-cao", "trang"):
    check(f"other salon refused: {path}", k.get(f"/salon/api/ngoc-tran/{path}").status_code == 403)
check("other salon cannot post", k.post("/salon/api/ngoc-tran/dang-bai", json={"trang": aid, "noi_dung": "x"},
                                        headers=H).status_code == 403)
check("anonymous refused", TestClient(main.app).get("/salon/api/ngoc-tran/khach").status_code == 401)

print(f"\n{len(_fails)} lỗi" if _fails else "\nTẤT CẢ OK")
sys.exit(1 if _fails else 0)
