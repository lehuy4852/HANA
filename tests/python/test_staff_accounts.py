"""Staff accounts reach one brain's training page and nothing else (2026-12-02).

    python tests/run.py staff_accounts      (no network)

Pins the contract of staff_accounts.py:
1. only the owner's BROWSER session creates, locks, deletes staff accounts (not an API token, not a staff cookie);
2. a staff cookie opens ONLY the white-listed /staff/* paths; every owner route answers 403;
3. a staff member reaches only the bots of their own brain; the brain never comes from the request;
4. locking, a new password or deleting ends their sessions at once.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import sys
import tempfile
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-staff-test-")
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"
os.environ.pop("JAVIS_ADMIN_PASSWORD", None)

from fastapi.testclient import TestClient   # noqa: E402
import config as c   # noqa: E402
import main          # noqa: E402
import chatbot_store  # noqa: E402
import staff_accounts  # noqa: E402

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
staff = TestClient(main.app, base_url="http://localhost:7777")
H = {"origin": "http://localhost:7777"}
r = owner.post("/auth/login", data={"username": "admin", "password": PW}, headers=H)
check("owner signs in", r.status_code == 200)

# One agent + bot in the default brain (the staff member's), one bot in another brain.
root = Path(main._brain_root("brain"))
(root / "agents").mkdir(parents=True, exist_ok=True)
(root / "agents" / "tro-ly-zalo.md").write_text("---\nname: Trợ lý Zalo\n---\n\nLời dặn cũ\n", encoding="utf-8")
BOTS = {
    "bot_mine": {"id": "bot_mine", "name": "Bot trung tâm", "brain": "brain", "enabled": True,
                 "agent": {"brain": "brain", "slug": "tro-ly-zalo"}},
    "bot_other": {"id": "bot_other", "name": "Bot của chủ", "brain": "/tmp/khong-phai-brain-nay", "enabled": True,
                  "agent": {"brain": "/tmp/khong-phai-brain-nay", "slug": "x"}},
}
chatbot_store.get_bot = lambda bid: BOTS.get(bid)
chatbot_store.list_bots = lambda: list(BOTS.values())

# 1. owner-only management
r = owner.get("/auth/staff")
check("owner lists staff", r.status_code == 200 and r.json().get("ok"))
check("owner gets the brain list to pick from", len(r.json().get("brains") or []) >= 1)
r = owner.post("/auth/staff", data={"username": "co.lan", "password": "nhansu123", "brain": "brain",
                                    "name": "Cô Lan"}, headers=H)
check("owner creates staff", r.status_code == 200 and r.json().get("ok"))
sid = r.json()["account"]["id"]
r = owner.post("/auth/staff", data={"username": "co.lan", "password": "nhansu123", "brain": "brain"}, headers=H)
check("duplicate username refused", r.status_code == 400)
r = owner.post("/auth/staff", data={"username": "admin", "password": "nhansu123", "brain": "brain"}, headers=H)
check("owner's username refused", r.status_code == 400)
r = owner.post("/auth/staff", data={"username": "ngan", "password": "123", "brain": "brain"}, headers=H)
check("short password refused", r.status_code == 400)
tok = c.create_api_token("t", "full")["token"]
anon = TestClient(main.app, base_url="http://localhost:7777")
r = anon.get("/auth/staff", headers={"authorization": "Bearer " + tok})
check("API token cannot list staff", r.status_code == 403)
r = anon.post("/auth/staff", data={"username": "hack", "password": "nhansu123", "brain": "brain"},
              headers={"authorization": "Bearer " + tok})
check("API token cannot create staff", r.status_code == 403)
check("no session cannot reach staff API", anon.get("/staff/me").status_code == 401)

# 2. sign-in
check("staff page is public", anon.get("/staff").status_code == 200)
r = staff.post("/staff/login", data={"username": "co.lan", "password": "sai-mat-khau"}, headers=H)
check("wrong password refused", r.status_code == 401)
main._LOGIN_FAILS.clear()
r = staff.post("/staff/login", data={"username": "Co.Lan ", "password": "nhansu123"}, headers=H)
check("staff signs in (name case and spaces ignored)", r.status_code == 200 and staff.cookies.get(staff_accounts.COOKIE))
check("staff cookie is not an owner session", not staff.cookies.get("javis_session"))
me = staff.get("/staff/me")
check("staff /me", me.status_code == 200 and me.json().get("user") == "co.lan")

# 3. white list: owner routes answer 403
for path in ("/agents", "/settings", "/brains", "/chatbots", "/auth/staff", "/auth/security", "/files/list",
             "/auth/tokens", "/agents/get?slug=tro-ly-zalo", "/brains/brain/agents/tro-ly-zalo.md"):
    rr = staff.get(path)
    check(f"staff GET {path} -> 403", rr.status_code == 403)
for path in ("/auth/staff", "/auth/password", "/agents", "/chatbots/bot_mine/update", "/brains/new"):
    rr = staff.post(path, data={"x": "1"}, headers=H)
    check(f"staff POST {path} -> 403", rr.status_code == 403)
try:
    with staff.websocket_connect("/ws") as ws:
        ws.receive_text()
    check("staff cookie cannot open the chat socket", False)
except Exception:
    check("staff cookie cannot open the chat socket", True)

# 4. own bot only
bots = staff.get("/staff/bots").json()["bots"]
check("staff sees only the bot of their brain", [b["id"] for b in bots] == ["bot_mine"])
check("other brain's bot is hidden (agent)", staff.get("/staff/agent?bot_id=bot_other").status_code == 404)
check("other brain's bot is hidden (try)", staff.post("/staff/try", data={"bot_id": "bot_other", "text": "hi"},
                                                      headers=H).status_code == 404)
a = staff.get("/staff/agent?bot_id=bot_mine").json()
check("staff reads the agent text", a.get("prompt") == "Lời dặn cũ")
r = staff.post("/staff/agent", data={"bot_id": "bot_mine", "prompt": "Lời dặn mới: xưng em, gọi phụ huynh là anh chị"},
               headers=H)
check("staff saves the agent text", r.status_code == 200)
txt = (root / "agents" / "tro-ly-zalo.md").read_text(encoding="utf-8")
check("frontmatter kept, body replaced", "name: Trợ lý Zalo" in txt and "Lời dặn mới" in txt and "Lời dặn cũ" not in txt)
check("old text backed up", any((root / "agents" / ".backup").glob("tro-ly-zalo.*.md")))

# documents
r = staff.post("/staff/doc", data={"bot_id": "bot_mine", "title": "Học phí lớp 5", "content": "Lớp 5: 1.200.000đ/tháng"},
               headers=H)
check("staff adds a document", r.status_code == 200 and r.json().get("slug") == "hoc-phi-lop-5")
check("document file written", (root / "tai-lieu-bot" / "hoc-phi-lop-5.md").is_file())
docs = staff.get("/staff/docs?bot_id=bot_mine").json()["docs"]
check("document attached to the agent", [d["slug"] for d in docs] == ["hoc-phi-lop-5"])
r = staff.post("/staff/doc", data={"bot_id": "bot_mine", "title": "x", "content": "y", "slug": "../../agents/tro-ly-zalo"},
               headers=H)
check("path tricks refused on edit", r.status_code == 404)
r = staff.get("/staff/doc?bot_id=bot_mine&slug=hoc-phi-lop-5")
check("staff reads the document", "1.200.000" in r.json().get("content", ""))
r = staff.post("/staff/doc/delete", data={"bot_id": "bot_mine", "slug": "hoc-phi-lop-5"}, headers=H)
check("staff deletes the document", r.status_code == 200 and not (root / "tai-lieu-bot" / "hoc-phi-lop-5.md").exists())
check("document detached", staff.get("/staff/docs?bot_id=bot_mine").json()["docs"] == [])

# links
r = staff.post("/staff/links", data={"bot_id": "bot_mine", "url": "https://evil.example/x"}, headers=H)
check("non-Google link refused", r.status_code == 400)
r = staff.post("/staff/links", data={"bot_id": "bot_mine", "url": "https://docs.google.com/spreadsheets/d/abc/edit"},
               headers=H)
check("Google link added", r.status_code == 200)
links = staff.get("/staff/agent?bot_id=bot_mine").json()["links"]
check("link listed", len(links) == 1)
r = staff.post("/staff/links/delete", data={"bot_id": "bot_mine", "link_id": links[0]["id"]}, headers=H)
check("link removed", r.status_code == 200 and staff.get("/staff/agent?bot_id=bot_mine").json()["links"] == [])

# 5. lock / password / delete end the session
r = owner.post("/auth/staff/update", data={"id": sid, "disabled": "1"}, headers=H)
check("owner locks staff", r.status_code == 200)
check("locked staff is signed out", staff.get("/staff/me").status_code == 401)
r = staff.post("/staff/login", data={"username": "co.lan", "password": "nhansu123"}, headers=H)
check("locked staff cannot sign in", r.status_code == 401)
main._LOGIN_FAILS.clear()
owner.post("/auth/staff/update", data={"id": sid, "disabled": "0"}, headers=H)
staff.post("/staff/login", data={"username": "co.lan", "password": "nhansu123"}, headers=H)
check("unlocked staff signs in again", staff.get("/staff/me").status_code == 200)
owner.post("/auth/staff/update", data={"id": sid, "password": "matkhaumoi9"}, headers=H)
check("new password signs the staff out", staff.get("/staff/me").status_code == 401)
staff.post("/staff/login", data={"username": "co.lan", "password": "matkhaumoi9"}, headers=H)
check("new password works", staff.get("/staff/me").status_code == 200)
r = owner.post("/auth/staff/delete", data={"id": sid}, headers=H)
check("owner deletes staff", r.status_code == 200)
check("deleted staff is signed out", staff.get("/staff/me").status_code == 401)
check("owner still signed in", owner.get("/auth/staff").status_code == 200)

# 6. teams and per-person permissions (2026-12-02)
BOTS["bot_mine2"] = {"id": "bot_mine2", "name": "Bot vận hành", "brain": "brain", "enabled": True,
                     "agent": {"brain": "brain", "slug": "tro-ly-zalo"}}
r = owner.post("/auth/staff/teams", data={"name": "Team Sale", "brain": "brain"}, headers=H)
check("owner creates a team", r.status_code == 200)
tsale = r.json()["team"]["id"]
r = owner.post("/auth/staff/teams", data={"name": "Team Vận hành", "brain": "brain"}, headers=H)
tvh = r.json()["team"]["id"]
check("owner gives bot_mine to Sale", owner.post("/auth/staff/teams/update", data={"id": tsale, "bots": "bot_mine"},
                                                 headers=H).status_code == 200)
owner.post("/auth/staff/teams/update", data={"id": tvh, "bots": "bot_mine2"}, headers=H)
r = owner.post("/auth/staff/teams/update", data={"id": tsale, "bots": "bot_other"}, headers=H)
check("a bot of another brain cannot join the team", r.status_code == 400)
r = owner.post("/auth/staff", data={"username": "sale.b", "password": "nhansu123", "team": tsale, "role": "member",
                                    "perms": "inbox,reply"}, headers=H)
check("owner creates a member with only inbox+reply", r.status_code == 200 and r.json()["account"]["perms"] == ["inbox", "reply"])
sb = r.json()["account"]["id"]
check("team account takes the team's brain", r.json()["account"]["brain"] == "brain")
s2 = TestClient(main.app, base_url="http://localhost:7777")
main._LOGIN_FAILS.clear()
s2.post("/staff/login", data={"username": "sale.b", "password": "nhansu123"}, headers=H)
me = s2.get("/staff/me").json()
check("/me tells team, role and perms", me.get("team") == "Team Sale" and me.get("role") == "member"
      and me.get("perms") == ["inbox", "reply"])
check("member sees only the Sale team's bot", [b["id"] for b in s2.get("/staff/bots").json()["bots"]] == ["bot_mine"])
check("Vận hành's bot hidden", s2.get("/staff/agent?bot_id=bot_mine2").status_code in (403, 404))
r = s2.post("/staff/agent", data={"bot_id": "bot_mine", "prompt": "x"}, headers=H)
check("no 'teach' permission: cannot edit the agent", r.status_code == 403)
owner.post("/auth/staff/update", data={"id": sb, "perms": "inbox,reply,teach"}, headers=H)
r = s2.post("/staff/agent", data={"bot_id": "bot_mine", "prompt": "Lời dặn của Sale B"}, headers=H)
check("ticking 'teach' works at once, no new sign-in", r.status_code == 200)
r = s2.post("/auth/staff/update", data={"id": sb, "perms": ",".join(staff_accounts.PERMS)}, headers=H)
check("a staff member cannot grant themselves permissions", r.status_code == 403)
owner.post("/auth/staff/update", data={"id": sb, "team": tvh}, headers=H)
check("moving to another team signs them out", s2.get("/staff/me").status_code == 401)
owner.post("/auth/staff/teams/delete", data={"id": tvh}, headers=H)
check("team deleted", not staff_accounts.get_team(tvh))
check("its members lose the team", staff_accounts.get_account(sb).get("team") == "")

print(f"\n{len(_fails)} lỗi" if _fails else "\nTẤT CẢ OK")
sys.exit(1 if _fails else 0)
