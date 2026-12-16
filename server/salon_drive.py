"""Đăng bài từ thư mục Google Drive (owner 2026-12-16): one Drive folder per Page, one sub-folder per post.

    📁 ĐĂNG BÀI - <Page>            <- its link is pasted once in /salon → Đăng bài
       📁 18-12 19h00 <any words>    <- one post; the NAME is when it goes out (day-month, 24-hour time)
           🖼 1.jpg 2.jpg …  or  🎬 1 video.mp4
           📄 caption               <- Google Docs or .txt: the exact text of the post
       📁 ĐÃ ĐĂNG                   <- optional, skipped

Why a public folder and an API key, not the salon's OAuth Drive (salon_cskh.py)? That one only sees files picked by
hand (scope drive.file): it cannot list a folder. Listing someone's folders needs a restricted Google scope and a
security audit. The salon shares each folder as "anyone with the link can view" (the photos are going on a public Page
anyway) and Hana reads it with one API key that Hana's owner makes once for every salon.

Safety rules, each pinned by tests/python/test_salon_drive.py:
- A post whose time had already passed when Hana first saw it is NEVER posted on its own ("quá giờ"): pasting the link
  of a folder full of last month's posts must not flood the Page. The salon can still press "Đăng ngay".
- A post with any problem (no time, no caption, no photo, photo and video mixed, too many photos) is not posted; the
  salon sees why and fixes it on Drive.
- Right before posting, Hana reads the post folder again, so an edit made on Drive up to that minute is what goes out.
- Once posted, a post is never posted again, whatever happens on Drive.
- Only the salon's own Pages (d["fanpage"]) can get a folder.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
import unicodedata
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import httpx
from fastapi import Request
from fastapi.responses import JSONResponse, Response

import salon_booking as sb
import salon_care as sc

API = "https://www.googleapis.com/drive/v3"
FOLDER = "application/vnd.google-apps.folder"
GDOC = "application/vnd.google-apps.document"
PHOTO_TYPES = ("image/jpeg", "image/png", "image/gif")
MAX_PHOTOS = sc.MAX_POST_PHOTOS
MAX_PHOTO = 15 << 20
MAX_VIDEO = 300 << 20
MAX_CAPTION = 5000
SCAN_EVERY_S = 900            # owner: "khoảng 15 phút một lần"
MANUAL_GAP_S = 15             # "Quét lại ngay" pressed twice
LATE_OK_S = 2 * 3600          # Hana was off at the post's time: still post it within 2 hours, never later
OLD_DAYS = 14                 # folders older than this are not even opened
KEEP_DONE_DAYS = 60
MAX_POST_FOLDERS = 300
REEL_MIN_MS, REEL_MAX_MS = 3000, 90000
FIELDS = "files(id,name,mimeType,size,modifiedTime,thumbnailLink,videoMediaMetadata(width,height,durationMillis)),nextPageToken"
STUCK_S = 1800
STATES = ("cho", "dang", "da_dang", "loi_dang", "qua_gio", "hoan")

_SCANNING: Dict[str, float] = {}
_LOCKS: Dict[str, asyncio.Lock] = {}
_THUMBS: Dict[str, Tuple[float, bytes, str]] = {}


# ---------------------------------------------------------------- API key (Hana's owner, once for every salon)
def _key_path():
    return sb._dir() / "drive" / "_khoa_thu_muc.json"


def api_key() -> str:
    """The key that reads public Drive folders: its own file, else the Picker key already saved in salon_cskh."""
    import salon_cskh
    own = salon_cskh._read(_key_path()).get("api_key") or ""
    return own or salon_cskh.app_cfg().get("api_key") or ""


def save_api_key(key: str) -> str:
    import salon_cskh
    key = str(key or "").strip()
    if not re.match(r"^[\w-]{20,80}$", key):
        return "Khoá API Google không đúng dạng (thường bắt đầu bằng AIza…)."
    salon_cskh._write(_key_path(), {"api_key": key, "luc": int(time.time())})
    return ""


# ---------------------------------------------------------------- reading Drive
def folder_id(link: Any) -> str:
    """The folder id in a Drive link (…/folders/<id>, ?id=<id>) or a bare id. "" when it is not one."""
    s = str(link or "").strip()
    m = re.search(r"/folders/([\w-]{10,100})", s) or re.search(r"[?&]id=([\w-]{10,100})", s)
    if m:
        return m.group(1)
    return s if re.fullmatch(r"[\w-]{10,100}", s) else ""


async def drive_get(path: str, params: dict) -> Tuple[int, bytes, str]:
    """GET from the Drive API with the API key: (status, body, content type). Replaced in tests (no network)."""
    async with httpx.AsyncClient(timeout=120, follow_redirects=True) as client:
        r = await client.get(f"{API}/{path}", params={**params, "key": api_key()})
    return r.status_code, r.content, r.headers.get("content-type", "")


async def url_get(url: str) -> Tuple[int, bytes, str]:
    """GET a Google thumbnail URL. Replaced in tests."""
    async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
        r = await client.get(url)
    return r.status_code, r.content, r.headers.get("content-type", "")


def _drive_error(st: int, body: bytes) -> str:
    try:
        err = (json.loads(body or b"{}").get("error") or {})
    except ValueError:
        err = {}
    why = " ".join(str(x.get("reason") or "") for x in err.get("errors") or []) + " " + str(err.get("message") or "")
    if "accessNotConfigured" in why or "has not been used" in why or "disabled" in why:
        return "Dự án Google của anh Huy chưa bật Google Drive API."
    if st == 400 and "key" in why.lower() or "API key not valid" in why or "keyInvalid" in why:
        return "Khoá API Google không đúng. Anh Huy kiểm tra lại khoá."
    if st in (403, 404):
        return ("Hana chưa mở được thư mục này. Trên Drive: chuột phải thư mục → Chia sẻ → Quyền truy cập chung: "
                "Bất kỳ ai có đường liên kết → Người xem.")
    if st == 429:
        return "Google đang giới hạn lượt đọc, Hana sẽ thử lại sau."
    return f"Google Drive trả lỗi {st}."


async def children(fid: str) -> Tuple[List[dict], str]:
    """Everything directly inside one folder (not in the bin)."""
    if not api_key():
        return [], "Anh Huy chưa nhập khoá API Google cho việc đọc thư mục Drive."
    out: List[dict] = []
    token = ""
    for _page in range(5):
        params = {"q": f"'{fid}' in parents and trashed=false", "fields": FIELDS, "pageSize": "200",
                  "supportsAllDrives": "true", "includeItemsFromAllDrives": "true", "orderBy": "name"}
        if token:
            params["pageToken"] = token
        st, body, _ct = await drive_get("files", params)
        if st != 200:
            return [], _drive_error(st, body)
        j = json.loads(body or b"{}")
        out += [x for x in j.get("files") or [] if isinstance(x, dict)]
        token = j.get("nextPageToken") or ""
        if not token:
            break
    return out, ""


async def folder_ok(fid: str) -> Tuple[str, str]:
    """(folder name, error): the link must open and be a folder."""
    if not api_key():
        return "", "Anh Huy chưa nhập khoá API Google cho việc đọc thư mục Drive."
    st, body, _ct = await drive_get(f"files/{fid}", {"fields": "id,name,mimeType", "supportsAllDrives": "true"})
    if st != 200:
        return "", _drive_error(st, body)
    meta = json.loads(body or b"{}")
    if meta.get("mimeType") != FOLDER:
        return "", "Link này là một file, không phải thư mục. Dán link của THƯ MỤC lớn của Page."
    return str(meta.get("name") or "")[:120], ""


async def read_text(f: dict) -> Tuple[str, str]:
    if f.get("mimeType") == GDOC:
        st, body, _ct = await drive_get(f"files/{f['id']}/export", {"mimeType": "text/plain"})
    else:
        if int(f.get("size") or 0) > 200_000:
            return "", "File caption quá dài."
        st, body, _ct = await drive_get(f"files/{f['id']}", {"alt": "media", "supportsAllDrives": "true"})
    if st != 200:
        return "", "Không đọc được file caption."
    text = body.decode("utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[\x00-\x09\x0b-\x1f]", " ", text).strip()
    return text[:MAX_CAPTION], ""


async def download(f: dict) -> Tuple[bytes, str]:
    st, body, _ct = await drive_get(f"files/{f['id']}", {"alt": "media", "supportsAllDrives": "true",
                                                         "acknowledgeAbuse": "true"})
    if st != 200 or not body:
        return b"", f"Không tải được \"{f.get('name')}\" từ Drive."
    return body, ""


# ---------------------------------------------------------------- the folder name -> the time
def _plain(s: Any) -> str:
    s = unicodedata.normalize("NFD", str(s or "")).replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in s if unicodedata.category(c) != "Mn").lower().strip()


_NAME = re.compile(r"^\s*(\d{1,2})\s*-\s*(\d{1,2})(?:\s*-\s*(\d{4}))?(?:\s+(\d{1,2})\s*[hH:]\s*(\d{0,2}))?(?=\s|$)")


def when_of(name: str, now: datetime) -> Tuple[int, str]:
    """"18-12 19h00 uốn" -> (unix time, ""). The year is this year, or next year when that date is long gone
    (a "05-01" folder made in December means January). An explicit "18-12-2027 19h00" is taken as written."""
    m = _NAME.match(str(name or ""))
    if not m:
        return 0, "Tên thư mục chưa có ngày giờ. Đặt tên kiểu 18-12 19h00."
    day, month, year, hour, minute = m.groups()
    if hour is None:
        return 0, f"Tên thư mục thiếu giờ. Đổi thành {int(day):02d}-{int(month):02d} 19h00 (giờ muốn đăng)."
    h, mi = int(hour), int(minute or 0)
    if h > 23 or mi > 59:
        return 0, "Giờ trong tên thư mục không có thật (giờ từ 0h00 đến 23h59)."
    y = int(year) if year else now.year
    try:
        at = datetime(y, int(month), int(day), h, mi, tzinfo=sb.TZ)
    except ValueError:
        return 0, "Ngày trong tên thư mục không có thật."
    if not year and at < now - timedelta(days=60):
        at = at.replace(year=y + 1)
    return int(at.timestamp()), ""


def _skip_folder(name: str) -> bool:
    return _plain(name).startswith(("da dang", "luu tru", "nhap"))


def _nat(name: str):
    return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", _plain(name))]


def classify(items: List[dict]) -> dict:
    """What one post folder holds and what is wrong with it."""
    photos, videos, caption, other, errs = [], [], None, [], []
    for f in sorted(items, key=lambda x: _nat(x.get("name") or "")):
        mime = str(f.get("mimeType") or "")
        stem = _plain(re.sub(r"\.[a-z0-9]{1,5}$", "", str(f.get("name") or ""), flags=re.I))
        if stem in ("caption", "noi dung", "content") and (mime == GDOC or mime.startswith("text/")):
            caption = caption or f
        elif mime in PHOTO_TYPES:
            photos.append(f)
        elif mime.startswith("video/"):
            videos.append(f)
        elif mime.startswith("image/"):
            other.append(f"Ảnh \"{f.get('name')}\" ({mime.split('/')[-1]}) Facebook không nhận, lưu lại dạng JPG.")
        elif mime != FOLDER:
            pass                                      # stray files (notes, .DS_Store) are ignored
    if not caption:
        errs.append("Chưa có file caption (Google Docs hoặc .txt tên là caption).")
    if not photos and not videos:
        errs.append("Chưa có ảnh hoặc video.")
    if photos and videos:
        errs.append("Vừa có ảnh vừa có video. Một bài chỉ để ảnh, hoặc chỉ 1 video.")
    if len(videos) > 1:
        errs.append("Có nhiều hơn 1 video. Một bài chỉ để 1 video.")
    if len(photos) > MAX_PHOTOS:
        errs.append(f"Quá {MAX_PHOTOS} ảnh ({len(photos)} ảnh).")
    for f in photos:
        if int(f.get("size") or 0) > MAX_PHOTO:
            errs.append(f"Ảnh \"{f.get('name')}\" nặng quá 15 MB.")
    for f in videos:
        if int(f.get("size") or 0) > MAX_VIDEO:
            errs.append(f"Video \"{f.get('name')}\" nặng quá 300 MB.")
    errs += other
    return {"photos": photos, "videos": videos, "caption": caption, "loi": errs}


def is_reel(v: dict) -> bool:
    m = v.get("videoMediaMetadata") or {}
    w, h, ms = int(m.get("width") or 0), int(m.get("height") or 0), int(m.get("durationMillis") or 0)
    return h > w > 0 and REEL_MIN_MS <= ms <= REEL_MAX_MS


def _sig(c: dict, caption_text: str) -> str:
    parts = [f"{f['id']}:{f.get('modifiedTime')}" for f in c["photos"] + c["videos"]] + [caption_text]
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:16]


async def read_post(sub: dict, now: datetime) -> dict:
    """One post folder -> its fields (time, media, caption, problems)."""
    when, err = when_of(sub.get("name") or "", now)
    out: Dict[str, Any] = {"thu_muc_id": sub["id"], "ten_thu_muc": str(sub.get("name") or "")[:120], "luc": when,
                           "anh": [], "video": None, "caption": "", "loi": [err] if err else [], "loi_ten": err,
                           "sig": ""}
    items, lerr = await children(sub["id"])
    if lerr:
        out["loi"].append(lerr)
        return out
    c = classify(items)
    out["loi"] += c["loi"]
    text = ""
    if c["caption"]:
        text, terr = await read_text(c["caption"])
        if terr:
            out["loi"].append(terr)
        elif not text:
            out["loi"].append("File caption đang trống.")
    out["caption"] = text
    out["anh"] = [{"id": f["id"], "ten": str(f.get("name") or "")[:120], "mime": f.get("mimeType"),
                   "thumb": f.get("thumbnailLink") or ""} for f in c["photos"][:MAX_PHOTOS]]
    if c["videos"]:
        v = c["videos"][0]
        out["video"] = {"id": v["id"], "ten": str(v.get("name") or "")[:120], "mime": v.get("mimeType"),
                        "thumb": v.get("thumbnailLink") or "", "reel": is_reel(v), "size": int(v.get("size") or 0)}
    out["sig"] = _sig(c, text)
    return out


# ---------------------------------------------------------------- state in the salon's book
def state(d: dict) -> dict:
    x = d.get("drive_dang") if isinstance(d.get("drive_dang"), dict) else {}
    x.setdefault("thu_muc", {})
    x.setdefault("bai", {})
    return x


def _lock(slug: str) -> asyncio.Lock:
    if slug not in _LOCKS:
        _LOCKS[slug] = asyncio.Lock()
    return _LOCKS[slug]


def _merge(old: Optional[dict], new: dict, page: dict, now_ts: int, first_seen: bool) -> dict:
    """The stored post after a scan. Posted (or being posted) posts are frozen."""
    if old and old.get("trang_thai") in ("da_dang", "dang"):
        return old
    p = {**(old or {}), **new, "trang": page["id"], "ten_trang": page["ten"]}
    st = (old or {}).get("trang_thai")
    if st in ("hoan", "qua_gio", "loi_dang") and (old or {}).get("luc") == new["luc"]:
        if st == "loi_dang" and (old or {}).get("sig") != new["sig"]:
            st = "cho"                                  # fixed on Drive after a failed post: try again
        p["trang_thai"] = st
    elif new["luc"] and new["luc"] <= now_ts and first_seen:
        p["trang_thai"] = "qua_gio"                     # already past when the link was pasted: never auto-post
    elif new["luc"] and new["luc"] < now_ts - LATE_OK_S:
        p["trang_thai"] = "qua_gio"
    else:
        p["trang_thai"] = "cho"
    if p["trang_thai"] != "loi_dang":
        p.pop("loi_dang", None)
    p.setdefault("thay_luc", now_ts)
    return p


async def scan(slug: str, now: Optional[datetime] = None) -> dict:
    """Read every Page folder of the salon and refresh the post list. Returns {quet, loi}."""
    now = now or datetime.now(sb.TZ)
    now_ts = int(now.timestamp())
    d = sb._load(slug)
    if d is None:
        return {"quet": 0, "loi": "Không tìm thấy salon."}
    pages = {p["id"]: p for p in sc.salon_pages(d)}
    st = state(d)
    results: Dict[str, Tuple[dict, List[dict], str]] = {}
    for pid, conf in list(st["thu_muc"].items()):
        if pid not in pages or not conf.get("id"):
            continue
        subs, err = await children(conf["id"])
        if err:
            results[pid] = (conf, [], err)
            continue
        subs = [s for s in subs if s.get("mimeType") == FOLDER and not _skip_folder(s.get("name") or "")]
        known = {k for k in st["bai"] if k.startswith(pid + ":")}
        posts = []
        for s in subs[:MAX_POST_FOLDERS]:
            when, _e = when_of(s.get("name") or "", now)
            key = f"{pid}:{s['id']}"
            if when and when < now_ts - OLD_DAYS * 86400 and key not in known:
                continue                                    # old folder never seen: do not even open it
            old = st["bai"].get(key)
            if old and old.get("trang_thai") in ("da_dang", "dang"):
                posts.append(old)
                continue
            posts.append(await read_post(s, now))
        results[pid] = (conf, posts, "")
    async with _lock(slug):
        with sb._LOCK:
            d = sb._load(slug)
            st = state(d)
            seen_any = 0
            for pid, (conf, posts, err) in results.items():
                c = st["thu_muc"].get(pid)
                if not c:
                    continue
                c.update({"quet_luc": now_ts, "loi": err})
                if err:
                    continue
                c["lan_dau"] = False
                first = bool(conf.get("lan_dau"))
                keep = set()
                for p in posts:
                    key = f"{pid}:{p['thu_muc_id']}"
                    keep.add(key)
                    st["bai"][key] = _merge(st["bai"].get(key), p, pages[pid], now_ts, first)
                    seen_any += 1
                for key in [k for k in st["bai"] if k.startswith(pid + ":") and k not in keep]:
                    if st["bai"][key].get("trang_thai") != "da_dang":
                        st["bai"].pop(key)                  # folder deleted or moved to ĐÃ ĐĂNG before posting
            cut = now_ts - KEEP_DONE_DAYS * 86400
            st["bai"] = {k: v for k, v in st["bai"].items()
                         if not (v.get("trang_thai") == "da_dang" and (v.get("dang_luc") or 0) < cut)}
            st["quet_luc"] = now_ts
            d["drive_dang"] = st
            sb._save(slug, d)
    _SCANNING[slug] = time.time()
    return {"quet": seen_any, "loi": next((e for _c, _p, e in results.values() if e), "")}


# ---------------------------------------------------------------- posting
async def rupload(url: str, token: str, data: bytes) -> dict:
    """Send a Reel's bytes to Facebook's upload host. Replaced in tests."""
    async with httpx.AsyncClient(timeout=600) as client:
        r = await client.post(url, content=data, headers={"Authorization": f"OAuth {token}", "offset": "0",
                                                          "file_size": str(len(data))})
    try:
        j = r.json()
    except ValueError:
        j = {}
    if r.status_code >= 400 or (isinstance(j, dict) and j.get("error")):
        raise RuntimeError("Facebook không nhận video: " + str((j.get("error") or {}).get("message") or r.status_code)[:200])
    return j


async def send(page: dict, post: dict) -> Tuple[str, str]:
    """Put one post on its Page now. (Facebook id, error)."""
    token = sc._page_token(page["id"])
    if not token or not page.get("page_id"):
        return "", "Page chưa có mã kết nối. Anh Huy kết nối lại Page trong Hana."
    text = post.get("caption") or ""
    try:
        if post.get("video"):
            v = post["video"]
            data, err = await download(v)
            if err:
                return "", err
            if v.get("reel"):
                start = await sc.graph_post(f"{page['page_id']}/video_reels",
                                            {"upload_phase": "start", "access_token": token})
                vid = start.get("video_id")
                await rupload(start.get("upload_url") or f"https://rupload.facebook.com/video-upload/v21.0/{vid}",
                              token, data)
                await sc.graph_post(f"{page['page_id']}/video_reels",
                                    {"upload_phase": "finish", "video_id": vid, "video_state": "PUBLISHED",
                                     "description": text, "access_token": token})
                return str(vid or ""), ""
            res = await sc.graph_post(f"{page['page_id']}/videos", {"description": text, "access_token": token},
                                      {"source": (v.get("ten") or "video.mp4", data, v.get("mime") or "video/mp4")})
            return str(res.get("id") or ""), ""
        fbids = []
        for f in post.get("anh") or []:
            data, err = await download(f)
            if err:
                return "", err
            res = await sc.graph_post(f"{page['page_id']}/photos",
                                      {"published": "false", "access_token": token},
                                      {"source": (f.get("ten") or "anh.jpg", data, f.get("mime") or "image/jpeg")})
            fbids.append(res.get("id"))
        body: Dict[str, Any] = {"message": text, "access_token": token}
        for i, fid in enumerate(x for x in fbids if x):
            body[f"attached_media[{i}]"] = '{"media_fbid":"%s"}' % fid
        res = await sc.graph_post(f"{page['page_id']}/feed", body)
        return str(res.get("id") or ""), ""
    except Exception as e:  # noqa: BLE001
        return "", str(e)[:300]


def _set(slug: str, key: str, **fields) -> Optional[dict]:
    with sb._LOCK:
        d = sb._load(slug)
        if d is None:
            return None
        st = state(d)
        p = st["bai"].get(key)
        if not p:
            return None
        p.update(fields)
        d["drive_dang"] = st
        sb._save(slug, d)
        return dict(p)


async def post_one(slug: str, key: str, actor: str = "Hana (tự đăng từ Drive)", now: Optional[datetime] = None,
                   manual: bool = False) -> Tuple[dict, str]:
    """Read the post folder once more, then post it. Used by the loop and by "Đăng ngay"."""
    now = now or datetime.now(sb.TZ)
    async with _lock(slug):
        d = sb._load(slug)
        if d is None:
            return {}, "Không tìm thấy salon."
        p = state(d)["bai"].get(key)
        if not p:
            return {}, "Không tìm thấy bài."
        if p.get("trang_thai") in ("da_dang", "dang"):
            return p, "Bài này đã đăng rồi." if p.get("trang_thai") == "da_dang" else "Bài đang được đăng."
        page = {x["id"]: x for x in sc.salon_pages(d)}.get(p.get("trang"))
        if not page:
            return p, "Page này không còn gắn với salon."
        fresh = await read_post({"id": p["thu_muc_id"], "name": p.get("ten_thu_muc")}, now)
        # "Đăng ngay" may post a folder whose NAME has no time: the time only matters for posting on its own.
        real = [e for e in fresh["loi"] if not (manual and e == fresh.get("loi_ten"))]
        if real:
            q = _set(slug, key, **{k: fresh[k] for k in ("anh", "video", "caption", "loi", "loi_ten", "sig")})
            return q or p, real[0]
        _set(slug, key, trang_thai="dang", bat_dau=int(time.time()), loi=[], loi_ten="",
             **{k: fresh[k] for k in ("anh", "video", "caption", "sig")})
        p = {**p, **fresh, "loi": []}
    fb_id, err = await send(page, p)
    now_ts = int(time.time())
    if err:
        q = _set(slug, key, trang_thai="loi_dang", loi_dang=err, thu_luc=now_ts) or p
        return q, err
    q = _set(slug, key, trang_thai="da_dang", fb_id=fb_id, dang_luc=now_ts, boi=actor) or p
    with sb._LOCK:                                      # also in "Bài gần đây" with the hand-made posts
        d = sb._load(slug)
        if d is not None:
            item = {"id": "dr" + hashlib.sha1(key.encode()).hexdigest()[:8], "trang": page["id"],
                    "ten_trang": page["ten"], "noi_dung": p.get("caption") or "", "anh": [],
                    "anh_drive": [{"id": x["id"], "ten": x["ten"]} for x in p.get("anh") or []],
                    "video": bool(p.get("video")), "hen_luc": 0, "luc": now_ts, "boi": actor,
                    "fb_id": fb_id, "trang_thai": "da_dang", "loi": "", "tu_drive": p.get("ten_thu_muc")}
            d["bai_dang"] = ([item] + list(d.get("bai_dang") or []))[:sc.MAX_POSTS]
            sb._save(slug, d)
    return q, ""


def due(st: dict, now_ts: int) -> List[str]:
    return [k for k, p in sorted(st["bai"].items(), key=lambda kv: kv[1].get("luc") or 0)
            if p.get("trang_thai") == "cho" and not p.get("loi") and p.get("luc")
            and p["luc"] <= now_ts <= p["luc"] + LATE_OK_S]


async def tick(now: Optional[datetime] = None) -> None:
    """One pass: scan folders that are due a scan, post what is due, mark what was missed."""
    now = now or datetime.now(sb.TZ)
    now_ts = int(now.timestamp())
    for slug in sb._slugs():
        d = sb._load(slug)
        if d is None or not state(d)["thu_muc"]:
            continue
        if time.time() - _SCANNING.get(slug, 0) >= SCAN_EVERY_S:
            try:
                await scan(slug, now)
            except Exception as e:  # noqa: BLE001
                print(f"[salon] drive scan {slug}: {type(e).__name__}: {e}")
            d = sb._load(slug) or d
        st = state(d)
        for key in due(st, now_ts):
            await post_one(slug, key, now=now)
        late = [k for k, p in st["bai"].items() if p.get("trang_thai") == "cho" and p.get("luc")
                and p["luc"] + LATE_OK_S < now_ts]
        for key in late:
            _set(slug, key, trang_thai="qua_gio")
        stuck = [k for k, p in state(sb._load(slug) or d)["bai"].items()
                 if p.get("trang_thai") == "dang" and (p.get("bat_dau") or 0) < now_ts - STUCK_S]
        for key in stuck:                                   # Hana stopped mid-post: never guess, let a person check
            _set(slug, key, trang_thai="loi_dang",
                 loi_dang="Hana bị ngắt giữa lúc đăng. Xem Page đã có bài chưa rồi mới bấm Đăng ngay.")


async def _loop() -> None:
    await asyncio.sleep(40)
    while True:
        try:
            await tick()
        except Exception as e:  # noqa: BLE001 - the loop must outlive one broken salon
            print(f"[salon] drive loop: {type(e).__name__}: {e}")
        await asyncio.sleep(60)


# ---------------------------------------------------------------- view
def view(d: dict, owner: bool) -> dict:
    st = state(d)
    pages = sc.salon_pages(d)
    posts = sorted(st["bai"].values(), key=lambda p: (p.get("luc") or 9e12))
    cards = []
    for p in pages:
        c = st["thu_muc"].get(p["id"]) or {}
        mine = [x for x in posts if x.get("trang") == p["id"]]
        cards.append({"id": p["id"], "ten": p["ten"], "link": c.get("link") or "", "ten_thu_muc": c.get("ten") or "",
                      "quet_luc": c.get("quet_luc") or 0, "loi": c.get("loi") or "",
                      "cho": sum(1 for x in mine if x.get("trang_thai") == "cho" and not x.get("loi")),
                      "can_sua": sum(1 for x in mine if x.get("loi") and x.get("trang_thai") == "cho"),
                      "da_dang": sum(1 for x in mine if x.get("trang_thai") == "da_dang")})
    out = {"co_khoa": bool(api_key()), "trang": cards, "quet_luc": st.get("quet_luc") or 0, "chu": owner,
           "moi_quet_phut": SCAN_EVERY_S // 60,
           "bai": [{k: p.get(k) for k in ("trang", "ten_trang", "thu_muc_id", "ten_thu_muc", "luc", "caption", "loi",
                                          "trang_thai", "loi_dang", "fb_id", "dang_luc", "boi")}
                   | {"key": f"{p.get('trang')}:{p.get('thu_muc_id')}",
                      "anh": [{"id": a["id"], "ten": a["ten"]} for a in p.get("anh") or []],
                      "video": ({"id": p["video"]["id"], "ten": p["video"]["ten"], "reel": p["video"].get("reel")}
                                if p.get("video") else None)}
                   for p in posts]}
    if owner:
        out["khoa_rieng"] = bool(_own_key())
    return out


def _own_key() -> str:
    import salon_cskh
    return salon_cskh._read(_key_path()).get("api_key") or ""


def _thumb_of(d: dict, fid: str) -> str:
    for p in state(d)["bai"].values():
        for f in (p.get("anh") or []) + ([p["video"]] if p.get("video") else []):
            if f.get("id") == fid:
                return f.get("thumb") or ""
    return ""


# ---------------------------------------------------------------- routes
def register(app, opened, bad) -> None:
    @app.get("/salon/api/{slug}/dang-drive")
    def _view(request: Request, slug: str):
        d, r = opened(request, slug)
        if r:
            return r
        return {"ok": True, **view(d, sc._owner(request))}

    @app.post("/salon/api/{slug}/dang-drive/khoa")
    async def _key(request: Request, slug: str):
        if (r := sb._refused(request, slug)):
            return r
        if not sc._owner(request):
            return bad("Chỉ anh Huy nhập khoá API Google.", 403)
        err = save_api_key((await sb._json_body(request)).get("api_key"))
        return bad(err) if err else {"ok": True}

    @app.post("/salon/api/{slug}/dang-drive/thu-muc")
    async def _folder(request: Request, slug: str):
        """Paste (or clear) the Drive folder of one of the salon's Pages. The folder must open right away."""
        d, r = opened(request, slug)
        if r:
            return r
        body = await sb._json_body(request)
        pid = str(body.get("trang") or "")
        if pid not in {p["id"] for p in sc.salon_pages(d)}:
            return bad("Page này chưa gắn với salon.")
        link = str(body.get("link") or "").strip()[:500]
        if not link:
            with sb._LOCK:
                d = sb._load(slug)
                st = state(d)
                st["thu_muc"].pop(pid, None)
                st["bai"] = {k: v for k, v in st["bai"].items()
                             if not k.startswith(pid + ":") or v.get("trang_thai") == "da_dang"}
                d["drive_dang"] = st
                sb._save(slug, d)
            return {"ok": True, **view(d, sc._owner(request))}
        fid = folder_id(link)
        if not fid:
            return bad("Link chưa đúng. Trên Drive bấm chuột phải thư mục → Chia sẻ → Sao chép đường liên kết.")
        name, err = await folder_ok(fid)
        if err:
            return bad(err)
        with sb._LOCK:
            d = sb._load(slug)
            st = state(d)
            old = st["thu_muc"].get(pid) or {}
            same = old.get("id") == fid
            st["thu_muc"][pid] = {"id": fid, "link": link, "ten": name, "loi": "",
                                  "quet_luc": old.get("quet_luc", 0) if same else 0,
                                  "lan_dau": old.get("lan_dau", True) if same else True}
            if not same:                                     # a new folder: forget the old one's unposted posts
                st["bai"] = {k: v for k, v in st["bai"].items()
                             if not k.startswith(pid + ":") or v.get("trang_thai") == "da_dang"}
            d["drive_dang"] = st
            sb._save(slug, d)
        res = await scan(slug)
        d = sb._load(slug)
        return {"ok": True, "ten_thu_muc": name, "quet": res, **view(d, sc._owner(request))}

    @app.post("/salon/api/{slug}/dang-drive/quet")
    async def _scan_now(request: Request, slug: str):
        d, r = opened(request, slug)
        if r:
            return r
        if time.time() - _SCANNING.get(slug, 0) < MANUAL_GAP_S:
            return {"ok": True, "cho": True, **view(d, sc._owner(request))}
        _SCANNING[slug] = time.time()
        res = await scan(slug)
        d = sb._load(slug)
        return {"ok": True, "quet": res, **view(d, sc._owner(request))}

    @app.post("/salon/api/{slug}/dang-drive/bai")
    async def _act(request: Request, slug: str):
        """On one post: dang_ngay (post now), hoan (hold, Hana will not post it), bo_hoan (back to waiting)."""
        d, r = opened(request, slug)
        if r:
            return r
        body = await sb._json_body(request)
        key, act = str(body.get("key") or ""), str(body.get("viec") or "")
        p = state(d)["bai"].get(key)
        if not p:
            return bad("Không tìm thấy bài (bấm Quét lại ngay).", 404)
        if act == "dang_ngay":
            q, err = await post_one(slug, key, actor=sb._actor(request), manual=True)
            if err:
                return JSONResponse({"error": err, "bai": q}, status_code=400 if q.get("loi") else 502)
            return {"ok": True, **view(sb._load(slug), sc._owner(request))}
        if p.get("trang_thai") in ("da_dang", "dang"):
            return bad("Bài này đã đăng rồi.")
        if act == "hoan":
            _set(slug, key, trang_thai="hoan")
        elif act == "bo_hoan":
            late = (p.get("luc") or 0) + LATE_OK_S < time.time()
            _set(slug, key, trang_thai="qua_gio" if late else "cho")
        else:
            return bad("Việc không hợp lệ.")
        return {"ok": True, **view(sb._load(slug), sc._owner(request))}

    @app.get("/salon/api/{slug}/dang-drive/anh/{fid}")
    async def _thumb(request: Request, slug: str, fid: str):
        """A small picture of one photo/video of a scanned post. Only ids of this salon's posts: not an open proxy."""
        d, r = opened(request, slug)
        if r:
            return r
        url = _thumb_of(d, fid)
        host = urlparse(url).hostname or ""
        if not url or not (host.endswith(".googleusercontent.com") or host.endswith(".google.com")):
            return Response(status_code=404)
        hit = _THUMBS.get(url)
        if hit and time.time() - hit[0] < 1800:
            return Response(hit[1], media_type=hit[2], headers={"Cache-Control": "private, max-age=1800"})
        st, body, ct = await url_get(re.sub(r"=s\d+$", "=s400", url))
        if st != 200 or not ct.startswith("image/"):
            return Response(status_code=404)
        if len(_THUMBS) > 400:
            _THUMBS.clear()
        _THUMBS[url] = (time.time(), body, ct)
        return Response(body, media_type=ct, headers={"Cache-Control": "private, max-age=1800"})

    @app.on_event("startup")
    async def _start():
        asyncio.get_running_loop().create_task(_loop())
