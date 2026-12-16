"""Đăng bài từ thư mục Google Drive + phân quyền theo mục của tài khoản salon (2026-12-16, salon_drive.py).

    python tests/run.py salon_drive      (no network: Drive, Facebook and the Reels upload host are stubbed)

Pins:
1. the folder name is the time: "18-12 19h00" works, a name with no time or no date is refused with the fix to make;
2. a post that was already past when the link was pasted is never posted on its own (no flood of old posts);
3. a post with a problem (no caption, no photo, photo + video) is not posted and says why;
4. at its time Hana reads the folder AGAIN and posts what is there now; it never posts the same folder twice;
5. a vertical video of 3–90 s goes up as a Reel, another video as a video, photos as one post with all photos;
6. "Đăng ngay", "Tạm hoãn", "Bỏ hoãn"; a Facebook refusal is kept and a fix on Drive puts the post back in line;
7. only the salon's own Pages take a folder, only Hana's owner sets the Google key, the picture proxy serves only
   this salon's files, another salon reaches nothing;
8. a salon account limited to "Đăng bài" opens that and nothing else (API, /lich-hen, inbox), an older account with
   no limits keeps everything.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-salon-drive-test-")
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"
os.environ.pop("JAVIS_ADMIN_PASSWORD", None)

from fastapi.testclient import TestClient   # noqa: E402
import config as c          # noqa: E402
import main                 # noqa: E402
import salon_booking as sb  # noqa: E402
import salon_care as sc     # noqa: E402
import salon_drive as sd    # noqa: E402
import staff_accounts       # noqa: E402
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
check("owner signs in", owner.post("/auth/login", data={"username": "admin", "password": PW}, headers=H).status_code == 200)

# ---------------------------------------------------------------- 1. the name is the time
NOW = datetime(2026, 12, 16, 10, 0, tzinfo=sb.TZ)
t, e = sd.when_of("18-12 19h00", NOW)
check("18-12 19h00", t == int(datetime(2026, 12, 18, 19, 0, tzinfo=sb.TZ).timestamp()) and not e)
t, e = sd.when_of("18-12 19:30 uốn sóng hàn", NOW)
check("words after the time are fine, 19:30 too", t == int(datetime(2026, 12, 18, 19, 30, tzinfo=sb.TZ).timestamp()))
t, e = sd.when_of("5-1 8h30", NOW)
check("a January folder made in December is next year", t == int(datetime(2027, 1, 5, 8, 30, tzinfo=sb.TZ).timestamp()))
t, e = sd.when_of("18-12 19h", NOW)
check("19h = 19h00", t == int(datetime(2026, 12, 18, 19, 0, tzinfo=sb.TZ).timestamp()))
check("no time -> the fix to make", sd.when_of("18-12", NOW)[1].startswith("Tên thư mục thiếu giờ") and "18-12 19h00" in sd.when_of("18-12", NOW)[1])
check("no date -> refused", "chưa có ngày giờ" in sd.when_of("uốn sóng hàn", NOW)[1])
check("31-02 refused", "không có thật" in sd.when_of("31-02 10h00", NOW)[1])
check("25h00 refused", "không có thật" in sd.when_of("18-12 25h00", NOW)[1])
check("18/12 refused", sd.when_of("18/12 7 giờ tối", NOW)[0] == 0)
check("link -> folder id", sd.folder_id("https://drive.google.com/drive/folders/1AbCdEfGhIjKlMn?usp=sharing") == "1AbCdEfGhIjKlMn")
check("open?id= link", sd.folder_id("https://drive.google.com/open?id=1AbCdEfGhIjKlMn") == "1AbCdEfGhIjKlMn")
check("not a link", sd.folder_id("xin chào") == "")
check("ĐÃ ĐĂNG skipped", sd._skip_folder("ĐÃ ĐĂNG") and sd._skip_folder("Đã đăng tháng 11") and not sd._skip_folder("18-12 19h00"))

# ---------------------------------------------------------------- a fake Drive
FOLDER, GDOC = sd.FOLDER, sd.GDOC
META, KIDS, DATA = {}, {}, {}
PRIVATE = set()


def mk(fid, name, mime, parent=None, data=b"", **extra):
    META[fid] = {"id": fid, "name": name, "mimeType": mime, "size": str(len(data)), "modifiedTime": "1",
                 "thumbnailLink": f"https://lh3.googleusercontent.com/th-{fid}=s220", **extra}
    DATA[fid] = data
    if parent:
        KIDS.setdefault(parent, []).append(fid)


def rm(fid):
    for k in KIDS.values():
        if fid in k:
            k.remove(fid)


async def fake_drive(path, params):
    if path == "files":
        parent = params["q"].split("'")[1]
        if parent in PRIVATE:
            return 404, b'{"error":{"message":"File not found"}}', "application/json"
        return 200, json.dumps({"files": [META[x] for x in KIDS.get(parent, [])]}).encode(), "application/json"
    parts = path.split("/")
    fid = parts[1]
    if fid in PRIVATE or fid not in META:
        return 404, b'{"error":{"message":"File not found"}}', "application/json"
    if len(parts) == 3 and parts[2] == "export":
        return 200, DATA[fid], "text/plain"
    if params.get("alt") == "media":
        return 200, DATA[fid], META[fid]["mimeType"]
    return 200, json.dumps(META[fid]).encode(), "application/json"

sd.drive_get = fake_drive

THUMBS = []


async def fake_url(url):
    THUMBS.append(url)
    return 200, b"\x89PNGthumb", "image/png"

sd.url_get = fake_url

calls = []
fb_fail = {"on": False}


async def fake_graph(path, data, files=None):
    calls.append((path, dict(data), files))
    if fb_fail["on"]:
        raise RuntimeError("Facebook từ chối: (#200) thiếu quyền")
    if path.endswith("/video_reels") and data.get("upload_phase") == "start":
        return {"video_id": "reel99", "upload_url": "https://rupload.facebook.com/video-upload/v21.0/reel99"}
    if path.endswith("/video_reels"):
        return {"success": True}
    return {"id": {"feed": "123456_post", "photos": "ph" + str(len(calls)), "videos": "vid1"}[path.split("/")[-1]]}

sc.graph_post = fake_graph
rup = []


async def fake_rupload(url, token, data):
    rup.append((url, token, len(data)))
    return {"success": True}

sd.rupload = fake_rupload

# ---------------------------------------------------------------- salon, Pages, accounts
aid, _ = channel_accounts.create_account({"channel": "messenger", "token": "123456 PAGETOKEN secret", "external_id": "123456",
                                          "label": "Ngọc Trần Hair Salon", "brain": "/brains/NGỌC TRẦN HAIR"})
aid2, _ = channel_accounts.create_account({"channel": "messenger", "token": "777 TOKEN2 s", "external_id": "777",
                                           "label": "Chuyên Tóc Xoăn", "brain": "/brains/NGỌC TRẦN HAIR"})
other_aid, _ = channel_accounts.create_account({"channel": "messenger", "token": "999 T2 s", "external_id": "999",
                                                "label": "Page riêng của chủ", "brain": "/brains/LÊ HUY"})
check("owner gives the salon 2 Pages", owner.post("/salon/api/ngoc-tran/trang", json={"ids": [aid, aid2]}, headers=H).status_code == 200)


def account(user, **extra):
    r = owner.post("/auth/staff", data={"username": user, "password": "salon12345", "brain": "brain", "salon": "ngoc-tran",
                                        **extra}, headers=H)
    cl = TestClient(main.app, base_url="http://localhost:7777")
    cl.post("/staff/login", data={"username": user, "password": "salon12345"}, headers=H)
    return r.json().get("account") or {}, cl

full_acc, full = account("ngoctran")                      # made the old way: no "muc" -> everything
post_acc, poster = account("noidung", muc="dangbai", perms="")

# ---------------------------------------------------------------- 8. sections
check("old account keeps every section", full_acc.get("muc") == list(staff_accounts.SALON_SECTIONS))
check("new account: Đăng bài only", post_acc.get("muc") == ["dangbai"])
me = poster.get("/salon/me").json()
check("/salon/me tells the page which sections", me.get("muc") == ["dangbai"])
check("poster opens dang-drive", poster.get("/salon/api/ngoc-tran/dang-drive").status_code == 200)
check("poster opens the manual post list", poster.get("/salon/api/ngoc-tran/trang").status_code == 200)
for path in ("lich", "khach", "tong-quan", "bao-cao", "cham-khach", "zalo-salon", "web", "canh-bao", "dot-gui"):
    check(f"poster refused: {path}", poster.get(f"/salon/api/ngoc-tran/{path}").status_code == 403)
check("poster refused: bookings page", poster.get("/lich-hen").status_code == 403)
check("poster refused: the inbox", poster.get("/staff/inbox").status_code == 403)
check("poster refused: settings write", poster.post("/salon/api/ngoc-tran/cai-dat", json={"giong": "x"}, headers=H).status_code == 403)
check("full account still opens bookings", full.get("/salon/api/ngoc-tran/lich").status_code == 200)
check("full account opens customers", full.get("/salon/api/ngoc-tran/khach").status_code == 200)
r = owner.post("/auth/staff/update", data={"id": post_acc["id"], "muc": "dangbai,lich"}, headers=H)
check("owner widens the sections", r.status_code == 200 and r.json()["account"]["muc"] == ["lich", "dangbai"])
check("widening works at once", poster.get("/salon/api/ngoc-tran/lich").status_code == 200)
owner.post("/auth/staff/update", data={"id": post_acc["id"], "muc": "dangbai"}, headers=H)
check("narrowing works at once", poster.get("/salon/api/ngoc-tran/lich").status_code == 403)
check("unknown section names dropped", staff_accounts.clean_sections("dangbai,hack,lich") == ["lich", "dangbai"])
check("an unlisted new route is shut (fail-closed)", not staff_accounts.section_allowed("tinh-nang-moi", ["dangbai"]))
check("staff page lists the sections", owner.get("/auth/staff").json().get("salon_sections") == list(staff_accounts.SALON_SECTIONS))

# ---------------------------------------------------------------- 7. key + folders
ROOT1 = "ROOTsalon0000001"
mk(ROOT1, "ĐĂNG BÀI - Ngọc Trần Hair Salon", FOLDER)
mk("FILEnotfolder01", "anh.jpg", "image/jpeg", data=b"x")
r = poster.post("/salon/api/ngoc-tran/dang-drive/thu-muc", json={"trang": aid, "link": ROOT1}, headers=H)
check("no Google key yet -> says so", r.status_code == 400 and "khoá API" in r.json()["error"])
check("salon cannot set the key", poster.post("/salon/api/ngoc-tran/dang-drive/khoa", json={"api_key": "AIza" + "x" * 35},
                                             headers=H).status_code == 403)
check("bad key refused", owner.post("/salon/api/ngoc-tran/dang-drive/khoa", json={"api_key": "abc"}, headers=H).status_code == 400)
check("owner sets the key", owner.post("/salon/api/ngoc-tran/dang-drive/khoa", json={"api_key": "AIza" + "x" * 35},
                                       headers=H).status_code == 200)
check("key saved", sd.api_key().startswith("AIza") and poster.get("/salon/api/ngoc-tran/dang-drive").json()["co_khoa"])
check("a Page that is not the salon's refused",
      poster.post("/salon/api/ngoc-tran/dang-drive/thu-muc", json={"trang": other_aid, "link": ROOT1}, headers=H).status_code == 400)
check("a file link refused", "không phải thư mục" in poster.post("/salon/api/ngoc-tran/dang-drive/thu-muc",
                                                                   json={"trang": aid, "link": "FILEnotfolder01"}, headers=H).json()["error"])
PRIVATE.add("PRIVfolder00001")
mk("PRIVfolder00001", "riêng", FOLDER)
r = poster.post("/salon/api/ngoc-tran/dang-drive/thu-muc", json={"trang": aid, "link": "PRIVfolder00001"}, headers=H)
check("a folder not shared -> how to share it", r.status_code == 400 and "Bất kỳ ai có đường liên kết" in r.json()["error"])

real_now = sb._now()
name_of = lambda dt: dt.strftime("%d-%m %Hh%M")  # noqa: E731
past = real_now - timedelta(days=1)
soon = real_now + timedelta(days=1)
JPG = b"\xff\xd8\xff" + b"1" * 200


def post_folder(fid, when_name, parent=ROOT1, photos=2, caption="Uốn sóng Hàn ✨", video=None, gdoc=True):
    mk(fid, when_name, FOLDER, parent)
    for i in range(photos):
        mk(f"{fid}p{i}", f"{i + 1}.jpg", "image/jpeg", fid, JPG)
    if video:
        mk(f"{fid}v", "video.mp4", "video/mp4", fid, b"\x00" * 5000, videoMediaMetadata=video)
    if caption is not None:
        mk(f"{fid}c", "caption" if gdoc else "caption.txt", GDOC if gdoc else "text/plain", fid, caption.encode())

post_folder("OLDpost00000001", name_of(past))                         # already past when the link is pasted
post_folder("NEXTpost0000001", name_of(soon) + " uon song han")        # tomorrow
post_folder("NOCAPpost000001", name_of(soon + timedelta(hours=1)), caption=None)
post_folder("MIXpost00000001", name_of(soon + timedelta(hours=2)), video={"width": 1080, "height": 1920, "durationMillis": 30000})
post_folder("NOTIMEpost00001", soon.strftime("%d-%m"))
mk("DONEfolder00001", "ĐÃ ĐĂNG", FOLDER, ROOT1)
post_folder("INDONEpost00001", name_of(soon), parent="DONEfolder00001")
mk("NOTEfile0000001", "ghi chú.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", ROOT1)

r = poster.post("/salon/api/ngoc-tran/dang-drive/thu-muc",
                json={"trang": aid, "link": f"https://drive.google.com/drive/folders/{ROOT1}?usp=sharing"}, headers=H)
check("poster pastes the folder link", r.status_code == 200 and r.json()["ten_thu_muc"] == "ĐĂNG BÀI - Ngọc Trần Hair Salon")
view = r.json()
by = {b["thu_muc_id"]: b for b in view["bai"]}
check("ĐÃ ĐĂNG folder not read", "INDONEpost00001" not in by and "DONEfolder00001" not in by)
check("2. already-past post is never auto-posted", by["OLDpost00000001"]["trang_thai"] == "qua_gio")
check("tomorrow's post waits", by["NEXTpost0000001"]["trang_thai"] == "cho" and not by["NEXTpost0000001"]["loi"])
check("caption read from Google Docs", by["NEXTpost0000001"]["caption"] == "Uốn sóng Hàn ✨")
check("photos in name order", [a["ten"] for a in by["NEXTpost0000001"]["anh"]] == ["1.jpg", "2.jpg"])
check("3. no caption -> says so", any("caption" in x for x in by["NOCAPpost000001"]["loi"]))
check("3. photo + video -> says so", any("Vừa có ảnh vừa có video" in x for x in by["MIXpost00000001"]["loi"]))
check("3. no time -> says so", any("thiếu giờ" in x for x in by["NOTIMEpost00001"]["loi"]))
pg = {p["id"]: p for p in view["trang"]}[aid]
check("Page card counts", pg["cho"] == 1 and pg["can_sua"] == 3 and pg["ten_thu_muc"])
check("no Facebook call from a scan", calls == [])

# ---------------------------------------------------------------- 4. posting at the time
t_due = int(sd.when_of(by["NEXTpost0000001"]["ten_thu_muc"], real_now)[0])
at = datetime.fromtimestamp(t_due + 60, sb.TZ)
DATA["NEXTpost0000001c"] = "Uốn sóng Hàn – bản sửa phút chót".encode()     # edited on Drive after the last scan
sd._SCANNING["ngoc-tran"] = sd.time.time()                                  # no rescan: posting must re-read itself
asyncio.run(sd.tick(datetime.fromtimestamp(t_due - 120, sb.TZ)))
check("nothing before its time", calls == [])
asyncio.run(sd.tick(at))
feed = [x for x in calls if x[0] == "123456/feed"]
photos = [x for x in calls if x[0] == "123456/photos"]
check("posted at its time: 2 photos + 1 post", len(photos) == 2 and len(feed) == 1 and "attached_media[1]" in feed[0][1])
check("4. the caption is what is on Drive NOW", feed[0][1]["message"] == "Uốn sóng Hàn – bản sửa phút chót")
check("Page token used", feed[0][1]["access_token"] == "PAGETOKEN")
check("photo bytes from Drive", photos[0][2]["source"][1] == JPG)
j = poster.get("/salon/api/ngoc-tran/dang-drive").json()
b = {x["thu_muc_id"]: x for x in j["bai"]}["NEXTpost0000001"]
check("marked posted", b["trang_thai"] == "da_dang" and b["fb_id"] == "123456_post")
hist = poster.get("/salon/api/ngoc-tran/trang").json()["bai"]
check("also in Bài gần đây", hist and hist[0].get("tu_drive") and hist[0]["trang_thai"] == "da_dang")
n = len(calls)
asyncio.run(sd.tick(at + timedelta(minutes=1)))
sd._SCANNING.clear()
asyncio.run(sd.tick(at + timedelta(minutes=2)))
check("4. never posted twice (even after a rescan)", len(calls) == n)
check("the other problem posts were not posted", not any("777" in x[0] for x in calls) and len(feed) == 1)

# ---------------------------------------------------------------- new folder added later
calls.clear()
post_folder("LATEpost0000001", name_of(real_now - timedelta(minutes=10)), caption="Thêm sát giờ")
post_folder("VERYLATEpost001", name_of(real_now - timedelta(hours=5)), caption="Quá muộn")
sd._SCANNING.clear()
asyncio.run(sd.tick(real_now))
check("a folder added 10 min late is still posted", any(x[1].get("message") == "Thêm sát giờ" for x in calls))
check("a folder added 5 h late is not", not any(x[1].get("message") == "Quá muộn" for x in calls))
b = {x["thu_muc_id"]: x for x in poster.get("/salon/api/ngoc-tran/dang-drive").json()["bai"]}
check("5 h late -> quá giờ", b["VERYLATEpost001"]["trang_thai"] == "qua_gio")

# ---------------------------------------------------------------- 5. videos, 6. actions
ROOT2 = "ROOTxoan0000001"
mk(ROOT2, "ĐĂNG BÀI - Tóc Xoăn", FOLDER)
post_folder("REELpost0000001", name_of(soon), parent=ROOT2, photos=0, caption="Reels xoăn",
            video={"width": "1080", "height": "1920", "durationMillis": "30000"})
post_folder("WIDEpost0000001", name_of(soon + timedelta(hours=1)), parent=ROOT2, photos=0, caption="Video ngang",
            video={"width": "1920", "height": "1080", "durationMillis": "30000"}, gdoc=False)
r = poster.post("/salon/api/ngoc-tran/dang-drive/thu-muc", json={"trang": aid2, "link": ROOT2}, headers=H)
check("second Page gets its folder", r.status_code == 200)
b = {x["thu_muc_id"]: x for x in r.json()["bai"]}
check("vertical 30 s video = Reel", b["REELpost0000001"]["video"]["reel"] is True)
check("wide video = not a Reel", b["WIDEpost0000001"]["video"]["reel"] is False and b["WIDEpost0000001"]["caption"] == "Video ngang")
calls.clear()
key = b["REELpost0000001"]["key"]
r = poster.post("/salon/api/ngoc-tran/dang-drive/bai", json={"key": key, "viec": "dang_ngay"}, headers=H)
check("Đăng ngay a Reel", r.status_code == 200)
check("Reel: start, upload bytes, finish with caption",
      calls[0][1].get("upload_phase") == "start" and rup and rup[-1][1] == "TOKEN2" and rup[-1][2] == 5000
      and calls[-1][1].get("upload_phase") == "finish" and calls[-1][1]["description"] == "Reels xoăn"
      and calls[-1][1]["video_state"] == "PUBLISHED")
calls.clear()
key = b["WIDEpost0000001"]["key"]
check("Tạm hoãn", poster.post("/salon/api/ngoc-tran/dang-drive/bai", json={"key": key, "viec": "hoan"}, headers=H).status_code == 200)
asyncio.run(sd.tick(datetime.fromtimestamp(b["WIDEpost0000001"]["luc"] + 60, sb.TZ)))
check("a held post is not posted", calls == [])
sd._SCANNING.clear()
asyncio.run(sd.scan("ngoc-tran"))
check("hold survives a rescan", {x["key"]: x for x in poster.get("/salon/api/ngoc-tran/dang-drive").json()["bai"]}[key]["trang_thai"] == "hoan")
poster.post("/salon/api/ngoc-tran/dang-drive/bai", json={"key": key, "viec": "bo_hoan"}, headers=H)
check("Bỏ hoãn -> waits again", {x["key"]: x for x in poster.get("/salon/api/ngoc-tran/dang-drive").json()["bai"]}[key]["trang_thai"] == "cho")
fb_fail["on"] = True
r = poster.post("/salon/api/ngoc-tran/dang-drive/bai", json={"key": key, "viec": "dang_ngay"}, headers=H)
check("a Facebook refusal is shown", r.status_code == 502 and "từ chối" in r.json()["error"])
b2 = {x["key"]: x for x in poster.get("/salon/api/ngoc-tran/dang-drive").json()["bai"]}[key]
check("kept as Lỗi khi đăng", b2["trang_thai"] == "loi_dang" and "từ chối" in b2["loi_dang"])
fb_fail["on"] = False
calls.clear()
asyncio.run(sd.tick(datetime.fromtimestamp(b2["luc"] + 120, sb.TZ)))
check("a failed post is not retried on its own", calls == [])
DATA["WIDEpost0000001c"] = "Video ngang (sửa)".encode()
META["WIDEpost0000001c"]["modifiedTime"] = "2"
sd._SCANNING.clear()
asyncio.run(sd.scan("ngoc-tran"))
check("6. fixed on Drive -> back in line", {x["key"]: x for x in poster.get("/salon/api/ngoc-tran/dang-drive").json()["bai"]}[key]["trang_thai"] == "cho")
r = poster.post("/salon/api/ngoc-tran/dang-drive/bai", json={"key": key, "viec": "dang_ngay"}, headers=H)
check("wide video posted as a video with its caption", r.status_code == 200 and calls[-1][0] == "777/videos"
      and calls[-1][1]["description"] == "Video ngang (sửa)" and calls[-1][2]["source"][2] == "video/mp4")
check("Đăng ngay twice refused", poster.post("/salon/api/ngoc-tran/dang-drive/bai", json={"key": key, "viec": "dang_ngay"},
                                             headers=H).status_code >= 400)
# manual post of an already-past post and of a folder with no time in its name
old_key = f"{aid}:OLDpost00000001"
check("Đăng ngay a quá giờ post", poster.post("/salon/api/ngoc-tran/dang-drive/bai", json={"key": old_key, "viec": "dang_ngay"},
                                              headers=H).status_code == 200)
nt_key = f"{aid}:NOTIMEpost00001"
check("Đăng ngay a folder with no time in its name", poster.post("/salon/api/ngoc-tran/dang-drive/bai",
                                                                 json={"key": nt_key, "viec": "dang_ngay"}, headers=H).status_code == 200)
r = poster.post("/salon/api/ngoc-tran/dang-drive/bai", json={"key": f"{aid}:NOCAPpost000001", "viec": "dang_ngay"}, headers=H)
check("Đăng ngay still refuses a post with no caption", r.status_code == 400 and "caption" in r.json()["error"])

# stuck mid-post (Hana restarted): never guessed, a person checks
sd._set("ngoc-tran", f"{aid}:MIXpost00000001", trang_thai="dang", bat_dau=int(real_now.timestamp()) - 4000)
asyncio.run(sd.tick(real_now))
b = {x["key"]: x for x in poster.get("/salon/api/ngoc-tran/dang-drive").json()["bai"]}[f"{aid}:MIXpost00000001"]
check("stuck post -> Lỗi, ask a person", b["trang_thai"] == "loi_dang" and "ngắt giữa lúc đăng" in b["loi_dang"])

# deleting a folder on Drive before its time removes it from the calendar
post_folder("GONEpost0000001", name_of(soon + timedelta(days=2)), caption="Sẽ xoá")
sd._SCANNING.clear()
asyncio.run(sd.scan("ngoc-tran"))
rm("GONEpost0000001")
asyncio.run(sd.scan("ngoc-tran"))
check("folder deleted on Drive -> gone from the calendar",
      f"{aid}:GONEpost0000001" not in {x["key"] for x in poster.get("/salon/api/ngoc-tran/dang-drive").json()["bai"]})

# ---------------------------------------------------------------- 7. thumbnails, other salon, removal
r = poster.get("/salon/api/ngoc-tran/dang-drive/anh/NEXTpost0000001p0")
check("thumbnail of a known photo", r.status_code == 200 and r.content == b"\x89PNGthumb" and THUMBS[-1].endswith("=s400"))
check("thumbnail of an unknown id refused", poster.get("/salon/api/ngoc-tran/dang-drive/anh/SOMEOTHERfile01").status_code == 404)
other = os.path.join(os.environ["JAVIS_STATE_DIR"], "salon", "khac.json")
with open(other, "w", encoding="utf-8") as f:
    json.dump({"ten": "Salon khác", "tho": [{"id": "a", "ten": "A", "ngay_nghi": []}],
               "dich_vu": [{"id": "cat", "ten": "Cắt", "phut": 60}], "lich": []}, f)
owner.post("/auth/staff", data={"username": "khac", "password": "salon12345", "brain": "brain", "salon": "khac"}, headers=H)
k = TestClient(main.app, base_url="http://localhost:7777")
k.post("/staff/login", data={"username": "khac", "password": "salon12345"}, headers=H)
check("other salon refused: list", k.get("/salon/api/ngoc-tran/dang-drive").status_code == 403)
check("other salon refused: post now", k.post("/salon/api/ngoc-tran/dang-drive/bai", json={"key": old_key, "viec": "dang_ngay"},
                                              headers=H).status_code == 403)
check("other salon refused: thumbnail", k.get("/salon/api/ngoc-tran/dang-drive/anh/NEXTpost0000001p0").status_code == 403)
check("anonymous refused", TestClient(main.app).get("/salon/api/ngoc-tran/dang-drive").status_code == 401)
r = poster.post("/salon/api/ngoc-tran/dang-drive/thu-muc", json={"trang": aid2, "link": ""}, headers=H)
left = [x for x in r.json()["bai"] if x["trang"] == aid2]
check("removing a folder keeps only posted history", r.status_code == 200 and left and all(x["trang_thai"] == "da_dang" for x in left))

print(f"\n{len(_fails)} lỗi" if _fails else "\nTẤT CẢ OK")
sys.exit(1 if _fails else 0)
