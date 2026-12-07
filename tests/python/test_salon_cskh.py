"""Salon account batch 3 (2026-12-08, salon_cskh.py + salon_care.py): the "Chăm sóc khách hàng" section, multi-Page
posts and the salon's own Google Drive.

    python tests/run.py salon_cskh      (no network)

Pins:
1. "hỏi thăm" N days after a visit: a perm and a colour get their own message;
2. a sent care item remembers who it was for; the results page counts it and sees a booking made afterwards;
3. the salon switches its Zalo assistant between "chosen people" and "every private chat" and friend auto-accept,
   only on a nick it was given, never to "groups too";
4. "the assistant reads customer data" writes one chat-scoped file per customer with a Zalo account (no staff note)
   and deletes them all when switched off;
5. auto-send sends at most N per slot from the salon's nick, sets aside a number with no Zalo, runs a slot once a day;
6. one post goes to several Pages, each with its own time; photos picked from Drive go to Facebook;
7. Google Drive: only Hana's owner enters the Google app; a salon signs in through a one-time state; its token stays
   per salon; disconnect removes it; another salon reaches none of it.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-salon-cskh-test-")
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"
os.environ.pop("JAVIS_ADMIN_PASSWORD", None)

from fastapi.testclient import TestClient   # noqa: E402
import config as c          # noqa: E402
import main                 # noqa: E402
import salon_booking as sb  # noqa: E402
import salon_care as sc     # noqa: E402
import salon_cskh as cs     # noqa: E402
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
H = {"origin": "http://localhost:7777"}
owner = TestClient(main.app, base_url="http://localhost:7777")
owner.post("/auth/login", data={"username": "admin", "password": PW}, headers=H)
owner.post("/auth/staff", data={"username": "ngoctran", "password": "salon12345", "brain": "brain",
                                "name": "Chị Ngọc", "salon": "ngoc-tran", "role": "lead"}, headers=H)
salon = TestClient(main.app, base_url="http://localhost:7777")
check("salon signs in", salon.post("/staff/login", data={"username": "ngoctran", "password": "salon12345"},
                                   headers=H).status_code == 200)

today = sb._now().date()
D = lambda n: (today + timedelta(days=n)).isoformat()  # noqa: E731
d = sb._load("ngoc-tran")
sty = d["tho"][0]["id"]
d["dich_vu"] = [{"id": "uon", "ten": "Uốn sóng", "phut": 120}, {"id": "nhuom", "ten": "Nhuộm màu", "phut": 90},
                {"id": "cat", "ten": "Cắt tóc", "phut": 30}]


def bk(i, day, phone, name, svc, st="xong", tao=0):
    return {"id": f"b{i}", "ma": f"NT{i:06d}", "tho": sty, "dich_vu": svc, "phut": 60, "ngay": day, "gio": "10:00",
            "ten": name, "sdt": phone, "ghi_chu": "", "nguon": "web", "trang_thai": st, "da_nghe": True,
            "tao_luc": tao, "cap_nhat": 0}


d["lich"] = [bk(1, D(-3), "0911000001", "Chị Uốn", "Uốn sóng"), bk(2, D(-3), "0911000002", "Chị Nhuộm", "Nhuộm màu"),
             bk(3, D(-3), "0911000003", "Anh Cắt", "Cắt tóc"), bk(4, D(-20), "0911000004", "Chị Xa", "Cắt tóc")]
d["khach_ho_so"] = {"0911000001": {"ghi_chu": "khách khó tính, bí mật nội bộ"}}
sb._save("ngoc-tran", d)

# 1. hỏi thăm sau khi làm
care = salon.get("/salon/api/ngoc-tran/cham-khach").json()
ask = {x["ten"]: x for x in care["viec"] if x["loai"] == "hoi_tham"}
check("ask after 3 days: three customers", set(ask) == {"Chị Uốn", "Chị Nhuộm", "Anh Cắt"})
check("perm gets the perm message", "uốn" in ask["Chị Uốn"]["tin"] and "bóp lọn" in ask["Chị Uốn"]["tin"])
check("colour gets the colour message", "giữ màu" in ask["Chị Nhuộm"]["tin"])
check("other service gets the general message", "về nhà ổn không" in ask["Anh Cắt"]["tin"])
check("days filled in", "3 ngày" in ask["Chị Uốn"]["tin"])
check("ask days out of range refused", salon.post("/salon/api/ngoc-tran/cham-khach/cai-dat",
      json={"hoi_tham": {"so_ngay": 30}}, headers=H).status_code == 400)
r = salon.post("/salon/api/ngoc-tran/cham-khach/cai-dat", json={"hoi_tham": {"mau_uon": "Uốn {ten} ổn chứ?"}}, headers=H)
check("perm template editable", r.status_code == 200 and r.json()["cai_dat"]["hoi_tham"]["mau_uon"] == "Uốn {ten} ổn chứ?")
care = salon.get("/salon/api/ngoc-tran/cham-khach").json()
check("edited perm template used", any(x["tin"] == "Uốn Chị Uốn ổn chứ?" for x in care["viec"]))

# 2. mark + results
iid = ask["Anh Cắt"]["id"]
salon.post("/salon/api/ngoc-tran/cham-khach/danh-dau", json={"id": iid, "kieu": "gui"}, headers=H)
rec = sb._load("ngoc-tran")["cham_gui"][iid]
check("sent item remembers the customer", rec["key"] == "0911000003" and rec["ten"] == "Anh Cắt" and rec["kenh"] == "tay")
d = sb._load("ngoc-tran")
d["lich"].append(bk(5, D(7), "0911000003", "Anh Cắt", "Cắt tóc", st="moi", tao=int(time.time()) + 5))
sb._save("ngoc-tran", d)
res = salon.get(f"/salon/api/ngoc-tran/ket-qua-cham?tu={D(-1)}&den={D(0)}").json()
check("results count the sent message", res["gui"] == 1 and res["tay"] == 1 and res["tu_dong"] == 0)
check("results see the booking after it", res["dat_lai"] == 1 and res["ds"][0]["dat_lai"].startswith(D(7)))

# 3. Zalo assistant switches
sc.zalo_all = lambda: [{"id": "z1", "ten": "Zalo Ngọc Trần"}, {"id": "z9", "ten": "Nick riêng anh Huy"}]
BOT = {"id": "bot_1", "name": "Trợ lý Zalo Ngọc Trần", "audience": "chon", "people": [], "nhan_ket_ban": False,
       "brain": "NGOC"}
cs.nick_bot = lambda cid: dict(BOT) if cid in ("z1", "z9") else None
patches = []


def fake_update(bot_id, patch):
    patches.append((bot_id, patch))
    BOT.update({("audience" if k == "audience" else k): v for k, v in patch.items()})
    return True, ""

cs.bot_update = fake_update
cs.intake_why = lambda cid: "" if BOT["nhan_ket_ban"] and BOT["audience"] != "chon" else "off"
st = salon.get("/salon/api/ngoc-tran/zalo-salon").json()
check("no nick before the owner hands one", st["nick"] == [])
owner.post("/salon/api/ngoc-tran/canh-bao/nick", json={"ids": ["z1"]}, headers=H)
st = salon.get("/salon/api/ngoc-tran/zalo-salon").json()
check("status shows the nick and its assistant", st["nick"][0]["ten_tro_ly"] == "Trợ lý Zalo Ngọc Trần"
      and st["nick"][0]["che_do"] == "chon" and st["hom_nay"].get("hoi_tham") == 2)
check("salon cannot touch the owner's nick", salon.post("/salon/api/ngoc-tran/zalo-salon/tro-ly",
      json={"conn_id": "z9", "che_do": "nhom"}, headers=H).status_code == 403)
check("salon cannot open groups", salon.post("/salon/api/ngoc-tran/zalo-salon/tro-ly",
      json={"conn_id": "z1", "che_do": "all"}, headers=H).status_code == 400)
r = salon.post("/salon/api/ngoc-tran/zalo-salon/tro-ly", json={"conn_id": "z1", "che_do": "nhom", "nhan_ket_ban": True},
               headers=H)
check("salon: answer every private chat + accept friends", r.status_code == 200
      and patches[-1] == ("bot_1", {"audience": "nhom", "nhan_ket_ban": True})
      and r.json()["nick"][0]["nhan_ket_ban"] is True and "Đang tự nhận" in r.json()["nick"][0]["ket_ban"])

# 4. the assistant reads customer data
brains = Path(tempfile.mkdtemp(prefix="brain-"))
cs.brain_root = lambda name: brains / name
UIDS = {"0911000001": "7001", "0911000002": "7002"}


async def fake_uid(conn_id, phone, live):
    return (UIDS[phone], "ok", False) if phone in UIDS else ("", "khong_zalo", False)

cs.find_uid = fake_uid
r = salon.post("/salon/api/ngoc-tran/zalo-salon/doc-khach", json={"bat": True}, headers=H).json()
f1 = brains / "NGOC" / "rieng-theo-nhom" / "7001" / "ho-so-khach-ngoc-tran.md"
check("one file per customer with Zalo", f1.is_file() and (brains / "NGOC/rieng-theo-nhom/7002/ho-so-khach-ngoc-tran.md").is_file()
      and r["dong_bo"]["co_zalo"] == 2 and r["dong_bo"]["khong_zalo"] == 2)
txt = f1.read_text(encoding="utf-8")
check("file holds visits, not the staff note", "Chị Uốn" in txt and "Uốn sóng" in txt and "khó tính" not in txt)
r = salon.post("/salon/api/ngoc-tran/zalo-salon/doc-khach", json={"bat": False}, headers=H).json()
check("switched off: files removed", not f1.exists() and not any((brains / "NGOC" / "rieng-theo-nhom").glob("*/*.md")))

# 5. auto-send
check("auto-send needs kinds", salon.post("/salon/api/ngoc-tran/tu-gui", json={"bat": True, "loai": []},
                                           headers=H).status_code == 400)
check("auto-send refuses a night slot", salon.post("/salon/api/ngoc-tran/tu-gui", json={"khung": ["23:30"]},
                                                    headers=H).status_code == 400)
check("auto-send refuses the owner's nick", salon.post("/salon/api/ngoc-tran/tu-gui", json={"conn_id": "z9"},
                                                        headers=H).status_code == 400)
r = salon.post("/salon/api/ngoc-tran/tu-gui", json={"bat": True, "loai": ["hoi_tham"], "moi_khung": 2,
                                                    "khung": ["09:30", "19:30"]}, headers=H)
check("auto-send on, nick picked by itself", r.status_code == 200 and r.json()["tu_gui"]["conn_id"] == "z1")
UIDS = {"0911000001": "7001"}
dms = []


async def fake_dm(conn_id, uid, text):
    dms.append((conn_id, uid, text))
    return True, ""

cs.zalo_dm = fake_dm
n = asyncio.run(cs.run_slot("ngoc-tran", gap=(0, 0)))
check("slot sends at most N, private chat, from the salon's nick", n == 1 and dms == [("z1", "7001", "Uốn Chị Uốn ổn chứ?")])
dd = sb._load("ngoc-tran")
check("auto-sent item marked", dd["cham_gui"]["hoi_tham:b1"]["kenh"] == "zalo_tu_dong")
check("number without Zalo set aside", "hoi_tham:b2" in dd["tu_gui_loi"])
n = asyncio.run(cs.run_slot("ngoc-tran", gap=(0, 0)))
check("next slot does not resend nor retry the set-aside one", n == 0 and len(dms) == 1)
res = salon.get(f"/salon/api/ngoc-tran/ket-qua-cham?tu={D(-1)}&den={D(0)}").json()
check("results split hand / automatic", res["tu_dong"] == 1 and res["tay"] == 1 and len(res["loi"]) == 1)
cfgx = cs.auto_settings(dd)
at = datetime.now(sb.TZ).replace(hour=9, minute=40)
check("slot due within 30 minutes", cs.due_slot(cfgx, [], at) == "09:30")
check("slot runs once a day", cs.due_slot(cfgx, ["09:30"], at) == "")
check("no slot at noon", cs.due_slot(cfgx, [], at.replace(hour=12)) == "")

# 6. multi-Page post + Drive photos
a1, _ = channel_accounts.create_account({"channel": "messenger", "token": "111 TOK1 s", "external_id": "111",
                                         "label": "Ngọc Trần Hair", "brain": "/brains/NT"})
a2, _ = channel_accounts.create_account({"channel": "messenger", "token": "222 TOK2 s", "external_id": "222",
                                         "label": "Ngọc Trần Academy", "brain": "/brains/NT"})
a3, _ = channel_accounts.create_account({"channel": "messenger", "token": "333 TOK3 s", "external_id": "333",
                                         "label": "Page của chủ", "brain": "/brains/LH"})
owner.post("/salon/api/ngoc-tran/trang", json={"ids": [a1, a2]}, headers=H)
calls = []


async def fake_graph(path, data, files=None):
    calls.append((path, dict(data), files))
    return {"id": "p_" + path.split("/")[0] if path.endswith("/feed") else "ph1"}

sc.graph_post = fake_graph
later = (sb._now() + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")
r = salon.post("/salon/api/ngoc-tran/dang-bai", json={"noi_dung": "Ưu đãi", "trang_ds": [{"trang": a1, "hen_luc": ""},
               {"trang": a2, "hen_luc": later}]}, headers=H)
ds = r.json().get("ds") or []
check("one post, two Pages, own times", r.status_code == 200 and [x["trang_thai"] for x in ds] == ["da_dang", "da_hen"]
      and {x[0] for x in calls} == {"111/feed", "222/feed"})
check("posts listed for the calendar", len(salon.get("/salon/api/ngoc-tran/trang").json()["bai"]) == 2)
check("a Page that is not the salon's refused", salon.post("/salon/api/ngoc-tran/dang-bai",
      json={"noi_dung": "x", "trang_ds": [{"trang": a1}, {"trang": a3}]}, headers=H).status_code == 400)
check("bad time on one Page refused", salon.post("/salon/api/ngoc-tran/dang-bai",
      json={"noi_dung": "x", "trang_ds": [{"trang": a1, "hen_luc": "2020-01-01T10:00"}]}, headers=H).status_code == 400)

# 7. Google Drive
check("salon cannot enter the Google app", salon.post("/salon/api/ngoc-tran/drive/ung-dung", json={}, headers=H).status_code == 403)
st = salon.get("/salon/api/ngoc-tran/drive").json()
check("not set up yet", st["cau_hinh"] is False and st["da_noi"] is False and "client_id" not in st)
check("bad client id refused", owner.post("/salon/api/ngoc-tran/drive/ung-dung", json={"client_id": "abc"},
                                          headers=H).status_code == 400)
APP = {"client_id": "12345-abcdef.apps.googleusercontent.com", "client_secret": "GOCSPX-secret_value_1",
       "api_key": "AIzaSyTESTKEY_abcdefghijklmnop", "app_id": "123456789012"}
r = owner.post("/salon/api/ngoc-tran/drive/ung-dung", json=APP, headers=H)
check("owner enters the Google app", r.status_code == 200 and r.json()["redirect"].endswith("/salon/drive/goi-lai"))
check("salon status hides the secret", "client_secret" not in json.dumps(salon.get("/salon/api/ngoc-tran/drive").json()))
url = salon.get("/salon/api/ngoc-tran/drive/ket-noi").json()["url"]
check("auth url asks drive.file only + offline", "drive.file" in url and "access_type=offline" in url
      and "drive.readonly" not in url)
state = url.split("state=")[1].split("&")[0]
gp = []


async def fake_post(u, data):
    gp.append((u, dict(data)))
    if "revoke" in u:
        return {}
    return {"access_token": "ya29.A", "refresh_token": "1//R", "expires_in": 3600}


async def fake_get(u, token, params=None):
    if "userinfo" in u:
        return 200, b'{"email": "salon@gmail.com"}', "application/json"
    if (params or {}).get("alt") == "media":
        return 200, b"\xff\xd8JPEGDATA", "image/jpeg"
    if u.endswith("/files/doc_not_image1"):
        return 200, b'{"id":"doc_not_image1","name":"a.pdf","mimeType":"application/pdf","size":"10"}', "application/json"
    return 200, b'{"id":"img_file_0001","name":"toc.jpg","mimeType":"image/jpeg","size":"9"}', "application/json"

cs.google_post, cs.google_get = fake_post, fake_get
anon = TestClient(main.app, base_url="http://localhost:7777")
r = anon.get(f"/salon/drive/goi-lai?code=abc&state={state}", follow_redirects=False)
check("Google comes back without a session", r.status_code == 303 and "drive=ok" in r.headers["location"])
check("same state cannot be used twice", "drive_loi" in anon.get(f"/salon/drive/goi-lai?code=abc&state={state}",
                                                                follow_redirects=False).headers["location"])
tokf = Path(os.environ["JAVIS_STATE_DIR"]) / "salon" / "drive" / "ngoc-tran.json"
check("token kept per salon", json.loads(tokf.read_text())["refresh_token"] == "1//R")
st = salon.get("/salon/api/ngoc-tran/drive").json()
check("salon sees it connected with its Gmail", st["da_noi"] and st["email"] == "salon@gmail.com")
check("picker token for the salon", salon.get("/salon/api/ngoc-tran/drive/token").json()["access_token"] == "ya29.A")
calls.clear()
r = salon.post("/salon/api/ngoc-tran/dang-bai", json={"noi_dung": "Từ Drive", "anh_drive": ["img_file_0001"],
               "trang_ds": [{"trang": a1}]}, headers=H)
check("Drive photo goes to Facebook", r.status_code == 200 and calls[0][0] == "111/photos"
      and calls[0][2]["source"][1] == b"\xff\xd8JPEGDATA" and r.json()["bai"]["anh_drive"][0]["ten"] == "toc.jpg")
check("a Drive file that is not a photo refused", salon.post("/salon/api/ngoc-tran/dang-bai",
      json={"noi_dung": "x", "anh_drive": ["doc_not_image1"], "trang_ds": [{"trang": a1}]}, headers=H).status_code == 502)
other = os.path.join(os.environ["JAVIS_STATE_DIR"], "salon", "khac.json")
with open(other, "w", encoding="utf-8") as f:
    json.dump({"ten": "Salon khác", "tho": [{"id": "a", "ten": "A"}], "dich_vu": [], "lich": []}, f)
owner.post("/auth/staff", data={"username": "khac", "password": "salon12345", "brain": "brain", "salon": "khac"}, headers=H)
k = TestClient(main.app, base_url="http://localhost:7777")
k.post("/staff/login", data={"username": "khac", "password": "salon12345"}, headers=H)
for path in ("drive", "drive/token", "drive/ket-noi", "zalo-salon", "ket-qua-cham", "tu-gui/nhat-ky"):
    check(f"other salon refused: {path}", k.get(f"/salon/api/ngoc-tran/{path}").status_code == 403)
check("other salon has no Drive of its own", k.get("/salon/api/khac/drive").json()["da_noi"] is False)
salon.post("/salon/api/ngoc-tran/drive/ngat", json={}, headers=H)
check("disconnect removes the token and revokes it", not tokf.exists() and any("revoke" in u for u, _ in gp))

print(f"\n{len(_fails)} lỗi" if _fails else "\nTẤT CẢ OK")
sys.exit(1 if _fails else 0)
