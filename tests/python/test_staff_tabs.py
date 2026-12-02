"""Staff tabs: groups, inbox, scheduled messages, temporary notices, training chat, history (2026-12-02).

    python tests/run.py staff_tabs      (no network, no model: the training model and the channel send are faked)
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

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-staff-tabs-test-")
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"
os.environ.pop("JAVIS_ADMIN_PASSWORD", None)

from fastapi.testclient import TestClient   # noqa: E402
import config as c   # noqa: E402
import main          # noqa: E402
import chatbot_store  # noqa: E402
import conversations  # noqa: E402
import staff_accounts  # noqa: E402
import staff_extras  # noqa: E402
import localefmt  # noqa: E402

_fails = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        _fails.append(name)


# ---------------- pure timing rules
tz = localefmt.tz()
fri = datetime(2026, 12, 4, 10, 0, tzinfo=tz)          # a Friday morning
s = {"kind": "weekly", "days": [4], "time": "19:00", "enabled": True, "last_run": 0}
nr = staff_extras.next_run(s, fri.timestamp())
check("weekly: next run is Friday 19:00", datetime.fromtimestamp(nr, tz).strftime("%a %H:%M") == "Fri 19:00")
s2 = dict(s, skip_dates=["2026-12-04"])
check("weekly: a skipped date moves to next week",
      datetime.fromtimestamp(staff_extras.next_run(s2, fri.timestamp()), tz).strftime("%d") == "11")
check("paused schedule has no next run", staff_extras.next_run(dict(s, enabled=False), fri.timestamp()) == 0)
check("bad time refused", staff_extras.clean_schedule({"text": "x", "targets": [1], "time": "25:00", "days": [1]})[1])
check("too many targets refused",
      staff_extras.clean_schedule({"text": "x", "targets": list(range(1, 20)), "time": "19:00", "days": [1]})[1])
check("one-off in the past refused",
      staff_extras.clean_schedule({"text": "x", "targets": [1], "kind": "once", "at": time.time() - 3600})[1])

# ---------------- server
PW = "matkhau123"
cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password(PW)))}
c.write_settings(cfg)
H = {"origin": "http://localhost:7777"}
owner = TestClient(main.app, base_url="http://localhost:7777")
owner.post("/auth/login", data={"username": "admin", "password": PW}, headers=H)

root = Path(main._brain_root("brain"))
(root / "agents").mkdir(parents=True, exist_ok=True)
(root / "agents" / "co-duyen.md").write_text("---\nname: Cô Duyên\n---\n\nEm là trợ lý trung tâm. Học phí lớp 5: 1.200.000đ.\n",
                                              encoding="utf-8")
BOTS = {"bot_d": {"id": "bot_d", "name": "Cô Duyên", "brain": "brain", "enabled": True, "accounts": [],
                  "audience": "nhom", "reply_when": "mention", "groups": [], "people": [],
                  "agent": {"brain": "brain", "slug": "co-duyen"}},
        "bot_x": {"id": "bot_x", "name": "Bot khác", "brain": "brain", "enabled": True, "accounts": [],
                  "agent": {"brain": "brain", "slug": "co-duyen"}}}
chatbot_store.get_bot = lambda bid: BOTS.get(bid)
chatbot_store.list_bots = lambda: list(BOTS.values())
PATCHES = []


def fake_update(bid, patch):
    PATCHES.append((bid, dict(patch)))
    if patch.get("audience") == "all" and not patch.get("xac_nhan_rui_ro") and BOTS[bid].get("audience") != "all":
        return False, chatbot_store.LOI_CHUA_XAC_NHAN_DOI_TUONG
    BOTS[bid].update({k: v for k, v in patch.items() if k in ("audience", "reply_when")})
    return True, ""


chatbot_store.update_bot = fake_update

t = owner.post("/auth/staff/teams", data={"name": "Team Sale", "brain": "brain"}, headers=H).json()["team"]["id"]
owner.post("/auth/staff/teams/update", data={"id": t, "bots": "bot_d"}, headers=H)
lead = owner.post("/auth/staff", data={"username": "duyen", "password": "nhansu123", "team": t, "role": "lead",
                                       "name": "Duyên"}, headers=H).json()["account"]["id"]
mem = owner.post("/auth/staff", data={"username": "saleb", "password": "nhansu123", "team": t, "role": "member",
                                      "perms": "inbox"}, headers=H).json()["account"]["id"]
L = TestClient(main.app, base_url="http://localhost:7777")
L.post("/staff/login", data={"username": "duyen", "password": "nhansu123"}, headers=H)
M = TestClient(main.app, base_url="http://localhost:7777")
M.post("/staff/login", data={"username": "saleb", "password": "nhansu123"}, headers=H)

# conversations of the two bots
def conv(bot, chat, title, group=True, text="Học phí lớp 5 bao nhiêu?"):
    r = conversations.ghi_su_kien({"channel": "telegram", "account_id": "acc_" + bot, "bot_id": bot,
                                   "external_chat_id": chat, "chat_type": "group" if group else "private",
                                   "chat_title": title, "sender_type": "customer", "sender_name": "Chị Hương",
                                   "text": text})
    return r["conversation_id"]


c5a = conv("bot_d", "-1001", "Phụ huynh lớp 5A")
c4b = conv("bot_d", "-1002", "Phụ huynh lớp 4B")
cx = conv("bot_x", "-1003", "Nhóm của bot khác")

# groups
r = L.get("/staff/groups?bot_id=bot_d")
check("lead reads the bot's groups setting", r.status_code == 200 and r.json()["audience"] == "nhom")
check("member without 'groups' cannot", M.get("/staff/groups?bot_id=bot_d").status_code == 403)
r = L.post("/staff/groups", data={"bot_id": "bot_d", "audience": "chon", "reply_when": "always", "groups": "-1001",
                                  "people": ""}, headers=H)
check("lead saves the groups", r.status_code == 200 and PATCHES[-1][1]["groups"] == "-1001")
r = L.post("/staff/groups", data={"bot_id": "bot_d", "audience": "all"}, headers=H)
check("'every chat' asks for confirmation first", r.status_code == 400 and r.json().get("need_confirm"))
r = L.post("/staff/groups", data={"bot_id": "bot_x", "audience": "chon"}, headers=H)
check("another team's bot refused", r.status_code == 404)

# inbox
rows = L.get("/staff/inbox?bot_id=bot_d").json()["conversations"]
check("inbox lists only this bot's chats", sorted(x["id"] for x in rows) == sorted([c5a, c4b]))
check("member with 'inbox' reads it", M.get("/staff/inbox?bot_id=bot_d").status_code == 200)
r = L.get(f"/staff/inbox/messages?bot_id=bot_d&conv_id={cx}")
check("a chat of another bot is refused", r.status_code == 404)
msgs = L.get(f"/staff/inbox/messages?bot_id=bot_d&conv_id={c5a}").json()["messages"]
check("messages readable", msgs and msgs[-1]["text"].startswith("Học phí"))
import routes.conversations as rc
SENT = []


async def fake_reply(cid, text, sender_name="Bạn", via="", take_over=True):
    SENT.append((cid, text, sender_name, via, take_over))
    return {"ok": True, "tiep_quan": take_over}


rc.owner_reply = fake_reply
r = M.post("/staff/inbox/reply", data={"bot_id": "bot_d", "conv_id": c5a, "text": "Dạ em gửi chị"}, headers=H)
check("member without 'reply' cannot answer", r.status_code == 403)
r = L.post("/staff/inbox/reply", data={"bot_id": "bot_d", "conv_id": c5a, "text": "Dạ em gửi chị"}, headers=H)
check("lead answers instead of the AI, under her name", r.status_code == 200 and SENT[-1][2] == "Duyên")
r = L.post("/staff/inbox/mode", data={"bot_id": "bot_d", "conv_id": c5a, "mode": "ai"}, headers=H)
check("hand the chat back to the AI", r.status_code == 200 and conversations.chi_tiet(c5a)["mode"] == "ai")
r = L.post("/staff/inbox/teach", data={"bot_id": "bot_d", "question": "Bảo lưu được không?",
                                       "answer": "Dạ được bảo lưu tối đa 1 tháng ạ."}, headers=H)
check("'fix and teach' writes the sample-answers document",
      r.status_code == 200 and "bảo lưu tối đa" in (root / "tai-lieu-bot" / "cau-tra-loi-mau.md").read_text(encoding="utf-8"))

# scheduled messages
tg = [x["id"] for x in L.get("/staff/targets?bot_id=bot_d").json()["targets"]]
check("targets are this bot's chats", sorted(tg) == sorted([c5a, c4b]))
r = L.post("/staff/schedules/save", data={"bot_id": "bot_d", "text": "Tối nay 19h30 học online: meet.google.com/x",
                                          "kind": "weekly", "days": "4", "time": "19:00", "targets": str(c5a)}, headers=H)
check("lead creates a weekly schedule", r.status_code == 200)
sid = r.json()["schedule"]["id"]
r = L.post("/staff/schedules/save", data={"bot_id": "bot_d", "text": "x", "kind": "weekly", "days": "4", "time": "19:00",
                                          "targets": str(cx)}, headers=H)
check("cannot target another bot's chat", r.status_code == 400)
check("member without 'schedule' cannot list", M.get("/staff/schedules?bot_id=bot_d").status_code == 403)
lst = L.get("/staff/schedules?bot_id=bot_d").json()["schedules"]
check("schedule listed with target names", lst and lst[0]["target_names"] == ["Phụ huynh lớp 5A"])
# run it as if it were Friday 19:00:30
when = datetime.now(tz)
while when.weekday() != 4:
    when += timedelta(days=1)
when = when.replace(hour=19, minute=0, second=30, microsecond=0)
SENDS = []


async def send(s, cid):
    SENDS.append((s["text"], cid))
    return True, ""


n = asyncio.run(staff_extras.run_due(send, now=when.timestamp(), sleep=lambda *_: asyncio.sleep(0)))
check("due schedule sends exactly the text", n == 1 and SENDS == [("Tối nay 19h30 học online: meet.google.com/x", c5a)])
n = asyncio.run(staff_extras.run_due(send, now=when.timestamp() + 40, sleep=lambda *_: asyncio.sleep(0)))
check("never sends twice for the same slot", n == 0)
r = L.post("/staff/schedules/toggle", data={"bot_id": "bot_d", "id": sid, "enabled": "0"}, headers=H)
check("pause works", r.status_code == 200 and not staff_extras.get_schedule(sid)["enabled"])
r = L.post("/staff/send-now", data={"bot_id": "bot_d", "text": "Thông báo họp phụ huynh", "targets": str(c4b)}, headers=H)
check("send now goes out at once, bot not muted", r.status_code == 200 and r.json()["sent"] == 1 and SENT[-1][4] is False)
check("delete works", L.post("/staff/schedules/delete", data={"bot_id": "bot_d", "id": sid}, headers=H).status_code == 200)

# notices
until = (datetime.now(tz) + timedelta(days=3)).strftime("%Y-%m-%d")
r = L.post("/staff/notices/save", data={"bot_id": "bot_d", "title": "Nghỉ lễ thứ 6", "content": "Thứ 6 nghỉ, học bù CN.",
                                        "until": until}, headers=H)
check("notice saved as a document the bot reads", r.status_code == 200 and
      any(d["slug"].startswith("thong-bao-") for d in L.get("/staff/docs?bot_id=bot_d").json()["docs"]))
staff_extras._write(staff_extras.NOTICES, [dict(x, until="2000-01-01") for x in staff_extras._read(staff_extras.NOTICES)])
main._staff_sweep_notices()
check("expired notice taken off the assistant",
      not any(d["slug"].startswith("thong-bao-") for d in L.get("/staff/docs?bot_id=bot_d").json()["docs"]))

# training chat: the model only proposes; apply does the change
async def fake_ask(prompt):
    assert "Học phí lớp 5" in prompt
    return json.dumps({"reply": "Em đề xuất cập nhật học phí.", "actions": [
        {"type": "prompt_replace", "find": "1.200.000đ", "replace": "1.300.000đ"},
        {"type": "schedule", "targets": [c5a], "text": "Nhắc học", "kind": "weekly", "days": [0], "time": "08:00"},
        {"type": "rm_rf", "path": "/"}]})


main._staff_train_ask = fake_ask
r = L.post("/staff/train", data={"bot_id": "bot_d", "message": "Học phí lớp 5 lên 1,3 triệu"}, headers=H)
acts = r.json().get("actions") or []
check("training chat returns proposals, unknown kinds dropped",
      r.status_code == 200 and [a["type"] for a in acts] == ["prompt_replace", "schedule"])
check("nothing changed before Apply", "1.200.000đ" in (root / "agents" / "co-duyen.md").read_text(encoding="utf-8"))
r = L.post("/staff/train/apply", data={"bot_id": "bot_d", "action": json.dumps(acts[0])}, headers=H)
check("Apply changes the instructions", r.status_code == 200 and
      "1.300.000đ" in (root / "agents" / "co-duyen.md").read_text(encoding="utf-8"))
check("member without 'chat_train' cannot", M.post("/staff/train", data={"bot_id": "bot_d", "message": "x"},
                                                   headers=H).status_code == 403)

# history
h = L.get("/staff/history").json()["items"]
check("lead sees the team's changes with names", h and any(x["who"] == "Duyên" for x in h))
check("member cannot see history", M.get("/staff/history").status_code == 403)

print(f"\n{len(_fails)} lỗi" if _fails else "\nTẤT CẢ OK")
sys.exit(1 if _fails else 0)
