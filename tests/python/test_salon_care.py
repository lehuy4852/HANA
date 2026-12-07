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

# 7. import the salon's own customer list (2026-12-05): name, phone, date of birth, last visit
check("excel day number", sc.parse_date("45000") == sc.date(2023, 3, 15))
check("date d/m/yy", sc.parse_date("21/7/25") == sc.date(2025, 7, 21))
check("phone without its leading 0", sc.import_phone("912345678") == "0912345678")
check("phone 9.12E+08 style", sc.import_phone("9.12345678E+08") == "0912345678")
check("phone +84", sc.import_phone("+84 912 345 678") == "0912345678")
old_last = (today - timedelta(days=70)).strftime("%d/%m/%Y")
rows = [{"ten": "Chị Nhập", "sdt": "966666666", "ngay_sinh": f"{today.day}/{today.month}/1992", "lan_cuoi": old_last},
        {"ten": "Chị Lan mới tên", "sdt": "0911111111", "ngay_sinh": "", "lan_cuoi": ""},
        {"ten": "Sai số", "sdt": "123", "ngay_sinh": "", "lan_cuoi": ""},
        {"ten": "Ngày sai", "sdt": "0977777777", "ngay_sinh": "45/45/1990", "lan_cuoi": ""},
        {"ten": "Trùng", "sdt": "0966666666", "ngay_sinh": "", "lan_cuoi": ""},
        {"ten": "", "sdt": "", "ngay_sinh": "", "lan_cuoi": ""}]
r = owner.post("/salon/api/ngoc-tran/khach/nhap", json={"rows": rows}, headers=H).json()
check("preview counts", r["moi"] == 1 and r["cap_nhat"] == 1 and r["so_loi"] == 3 and r["da_luu"] is False)
check("preview stores nothing", "0966666666" not in {x["key"] for x in owner.get("/salon/api/ngoc-tran/khach").json()["khach"]})
r = salon.post("/salon/api/ngoc-tran/khach/nhap", json={"rows": rows, "luu": True}, headers=H).json()
check("salon account saves the import", r["da_luu"] is True)
by = {x["key"]: x for x in owner.get("/salon/api/ngoc-tran/khach").json()["khach"]}
nh = by.get("0966666666", {})
check("imported customer listed", nh.get("ten") == "Chị Nhập" and "khach_cu" in nh.get("nhom", []) and "moi" not in nh.get("nhom", []))
check("birthday + year kept", nh.get("sinh_nhat") == f"{today.day}/{today.month}" and nh.get("nam_sinh") == 1992)
check("imported last visit counts", nh.get("so_ngay") == 70 and nh.get("lan_cuoi"))
check("known phone merged, not doubled", by["0911111111"]["ten"] == "Chị Lan mới tên" and by["0911111111"]["lan_den"] == 3)
care = owner.get("/salon/api/ngoc-tran/cham-khach").json()["viec"]
mine = [x for x in care if x["key"] == "0966666666"]
check("imported customer gets care (birthday)", any(x["loai"] == "sinh_nhat" for x in mine))
owner.post("/salon/api/ngoc-tran/cham-khach/cai-dat", json={"quay_lai": {"so_ngay": 45, "bat": True}}, headers=H)
care = owner.get("/salon/api/ngoc-tran/cham-khach").json()["viec"]
inv = next((x for x in care if x["key"] == "0966666666" and x["loai"] == "quay_lai"), None)
check("imported customer tagged 'long time no see' past 45 days", "lau_chua_quay" in
      {x["key"]: x for x in owner.get("/salon/api/ngoc-tran/khach").json()["khach"]}["0966666666"]["nhom"])
check("imported customer invited back, service reads 'tóc'", inv is not None and "làm tóc cách đây 70 ngày" in inv["tin"])
check("other salon cannot import", k.post("/salon/api/ngoc-tran/khach/nhap", json={"rows": rows, "luu": True}, headers=H).status_code == 403)

# an .xlsx built by hand (shared strings + a number cell for the phone, as Excel writes it)
import io, zipfile  # noqa: E401,E402
buf = io.BytesIO()
with zipfile.ZipFile(buf, "w") as z:
    z.writestr("xl/sharedStrings.xml", '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
               '<si><t>Tên khách</t></si><si><t>Số điện thoại</t></si><si><t>Ngày sinh</t></si><si><t>Ngày đến gần nhất</t></si>'
               '<si><t>Chị Excel</t></si></sst>')
    z.writestr("xl/worksheets/sheet1.xml", '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
               '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="C1" t="s"><v>2</v></c><c r="D1" t="s"><v>3</v></c></row>'
               '<row r="2"><c r="A2" t="s"><v>4</v></c><c r="B2"><v>988888888</v></c><c r="C2"><v>33000</v></c><c r="D2"><v>45900</v></c></row>'
               '</sheetData></worksheet>')
r = salon.post("/salon/api/ngoc-tran/khach/doc-file", content=buf.getvalue(), headers={**H, "content-type": "application/octet-stream"}).json()
check("xlsx read", r.get("dong") == [["Tên khách", "Số điện thoại", "Ngày sinh", "Ngày đến gần nhất"], ["Chị Excel", "988888888", "33000", "45900"]])
r = salon.post("/salon/api/ngoc-tran/khach/nhap", json={"rows": [{"ten": "Chị Excel", "sdt": "988888888", "ngay_sinh": "33000",
                                                                    "lan_cuoi": "45900"}]}, headers=H).json()
check("xlsx numbers become phone + dates", r["moi"] == 1 and r["so_loi"] == 0)
r = salon.post("/salon/api/ngoc-tran/khach/doc-file", content="Tên;SĐT\nA;0912000000\n".encode(), headers={**H, "content-type": "text/csv"}).json()
check("csv with ; read", r.get("dong") == [["Tên", "SĐT"], ["A", "0912000000"]])

# 7. complaints from the Page (2026-12-05): alert, holding line, Zalo slot
sc._SALON_OF["at"] = 0.0
check("complaint scope: private chat on the salon's Page", sc.complaint_scope({}, {"account_id": aid, "chat_type": "private"}))
check("complaint scope: not another Page", not sc.complaint_scope({}, {"account_id": other_aid, "chat_type": "private"}))
check("complaint scope: not a group", not sc.complaint_scope({}, {"account_id": aid, "chat_type": "group"}))
m1 = {"account_id": aid, "chat_type": "private", "chat_id": "psid1", "user_name": "Chị Mai"}
res = sc.complaint_handle({}, m1, "Tóc làm hôm qua khô xơ hết", "PHÀN NÀN: chê tóc uốn khô, muốn làm lại",
                          {"chat_id": "psid1", "conversation_id": 7})
check("complaint: holding line names the salon", "xin lỗi" in res["reply"] and res["human"] is True)
v = salon.get("/salon/api/ngoc-tran/canh-bao").json()
a1 = v["canh_bao"][0]
check("complaint: alert on /salon", v["chua_xu_ly"] == 1 and a1["loai"] == "phan_nan" and a1["khach"] == "Chị Mai"
      and a1["ghi_chu"] == "chê tóc uốn khô, muốn làm lại" and a1["zalo"] == "chua_noi")
sc.complaint_handle({}, m1, "Trả lời đi", "PHÀN NÀN: vẫn bực", {"chat_id": "psid1"})
check("complaint: one alert per customer per 30 minutes",
      salon.get("/salon/api/ngoc-tran/canh-bao").json()["chua_xu_ly"] == 1)
res = sc.complaint_handle({}, {**m1, "chat_id": "psid2", "user_name": "Anh Tú"}, "Bên mình có tuyển thợ không",
                          "CẦN NGƯỜI: hỏi tuyển dụng", {"chat_id": "psid2"})
check("needs-a-person: its own holding line and kind", "chuyển quản lý" in res["reply"]
      and salon.get("/salon/api/ngoc-tran/canh-bao").json()["canh_bao"][0]["loai"] == "can_nguoi")
txt = sc.zalo_text(sb._load("ngoc-tran"), a1)
check("Zalo text: fixed template", txt.startswith("⚠️ KHÁCH PHÀN NÀN") and "Chị Mai" in txt and "khô xơ" in txt)
sc.zalo_all = lambda: [{"id": "z1", "ten": "Nick salon"}, {"id": "z9", "ten": "Nick riêng của anh Huy"}]


async def fake_groups(conn_id):
    return ([{"id": "555", "ten": "Ngọc Trần quản lý", "so_nguoi": 4}], "") if conn_id == "z1" else ([], "")

sc.zalo_groups = fake_groups
check("salon cannot plug a nick it was not given", salon.post("/salon/api/ngoc-tran/canh-bao/zalo",
      json={"conn_id": "z9", "nhom_id": "123"}, headers=H).status_code == 403)
check("salon sees no nick before the owner hands one", salon.get("/salon/api/ngoc-tran/canh-bao").json()["nick_zalo"] == []
      and "tat_ca_nick" not in salon.get("/salon/api/ngoc-tran/canh-bao").json())
check("salon cannot hand nicks to itself", salon.post("/salon/api/ngoc-tran/canh-bao/nick", json={"ids": ["z1"]},
                                                      headers=H).status_code == 403)
r = owner.post("/salon/api/ngoc-tran/canh-bao/nick", json={"ids": ["z1", "khong-co"]}, headers=H)
check("owner hands the salon one nick", r.status_code == 200 and [n["id"] for n in r.json()["nick_zalo"]] == ["z1"])
check("salon sees only its nick", [n["id"] for n in salon.get("/salon/api/ngoc-tran/canh-bao").json()["nick_zalo"]] == ["z1"])
check("salon lists the groups of its nick",
      salon.get("/salon/api/ngoc-tran/canh-bao/nhom?conn_id=z1").json()["nhom"][0]["id"] == "555")
check("salon cannot list the groups of the owner's nick",
      salon.get("/salon/api/ngoc-tran/canh-bao/nhom?conn_id=z9").status_code == 403)
sent = []


async def fake_zalo(conn_id, thread_id, text):
    sent.append((conn_id, thread_id, text))
    return True, ""

sc.zalo_send = fake_zalo
r = salon.post("/salon/api/ngoc-tran/canh-bao/zalo", json={"conn_id": "z1", "nhom_id": "g-555", "ten_nhom": "Ngọc Trần quản lý",
                                                         "thu": True}, headers=H)
check("salon plugs the group itself + test message", r.status_code == 200 and r.json()["zalo"]["nhom_id"] == "555"
      and sent[-1][:2] == ("z1", "555"))
import asyncio  # noqa: E402


async def _complain():
    sc.complaint_handle({}, {**m1, "chat_id": "psid3", "user_name": "Chị Hà"}, "Nhân viên thái độ quá",
                        "PHÀN NÀN: chê thái độ", {"chat_id": "psid3"})
    await asyncio.sleep(0.05)

asyncio.run(_complain())
v = salon.get("/salon/api/ngoc-tran/canh-bao").json()
check("plugged: alert goes to the Zalo group", sent[-1][1] == "555" and "Chị Hà" in sent[-1][2]
      and v["canh_bao"][0]["zalo"] == "da_gui")
r = salon.post("/salon/api/ngoc-tran/canh-bao/xu-ly", json={"id": v["canh_bao"][0]["id"]}, headers=H).json()
check("salon marks an alert handled", r["chua_xu_ly"] == 2 and r["canh_bao"][0]["xong"] is True)
r = salon.post("/salon/api/ngoc-tran/canh-bao/cai-dat", json={"cau_phan_nan": "Dạ {salon} xin lỗi chị ạ"}, headers=H).json()
check("salon edits the holding line", r["cai_dat"]["cau_phan_nan"] == "Dạ {salon} xin lỗi chị ạ")
check("empty holding line refused", salon.post("/salon/api/ngoc-tran/canh-bao/cai-dat", json={"cau_can_nguoi": " "},
                                               headers=H).status_code == 400)
salon.post("/salon/api/ngoc-tran/canh-bao/cai-dat", json={"bat": False}, headers=H)
check("flow off: Page no longer in scope", not sc.complaint_scope({}, {"account_id": aid, "chat_type": "private"}))
check("other salon cannot read alerts", k.get("/salon/api/ngoc-tran/canh-bao").status_code == 403)

salon.post("/salon/api/ngoc-tran/canh-bao/cai-dat", json={"bat": True, "cau_phan_nan": "Salon xin lỗi chị vì trải nghiệm chưa tốt ạ, em sẽ gửi thông tin đến team để phản hồi lại mình sớm nhất ạ."}, headers=H)
sc._SALON_OF["at"] = 0.0
mm = {"account_id": aid, "chat_type": "private", "chat_id": "psid9"}
check("holding: the exact apology the Agent sent is caught",
      sc.complaint_holding({}, mm, "Salon xin lỗi chị vì trải nghiệm chưa tốt ạ, em sẽ gửi thông tin đến team để phản hồi lại mình sớm nhất ạ.").startswith("PHÀN NÀN"))
check("holding: a slightly reworded apology is caught",
      sc.complaint_holding({}, mm, "Dạ salon xin lỗi chị vì trải nghiệm chưa tốt ạ, em gửi thông tin đến team để phản hồi mình sớm nhất nha").startswith("PHÀN NÀN"))
check("holding: the wait line is caught as needs-a-person",
      sc.complaint_holding({}, mm, "Dạ câu này em xin phép chuyển quản lý salon trả lời mình ngay ạ, mình chờ em một chút nhé.").startswith("CẦN NGƯỜI"))
check("holding: an ordinary answer is not", sc.complaint_holding({}, mm, "Dạ tẩy 2 đến 3 lần mới lên màu trắng ạ, chị muốn đặt lịch không?") == "")
check("holding: another Page is not", sc.complaint_holding({}, {**mm, "account_id": other_aid}, "Salon xin lỗi chị vì trải nghiệm chưa tốt ạ") == "")

print(f"\n{len(_fails)} lỗi" if _fails else "\nTẤT CẢ OK")
sys.exit(1 if _fails else 0)
