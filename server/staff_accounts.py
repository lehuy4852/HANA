"""Staff accounts: a sign-in that reaches ONE brain's chatbot training page and nothing else (2026-12-02).

Why. The owner runs two projects in one Hana (his own work and his wife's maths centre). Staff at the centre must teach
the centre's Zalo bot every day, but the owner's sign-in is the whole machine: cookies, Fanpages, ad accounts, a shell.
A password per brain would not fix that (the shared sign-in still opens every page), so each staff member gets their
own account, tied to one brain.

How it stays safe, by structure rather than by checks spread over the app:
1. **Separate store, separate cookie.** Staff sessions live in `.staff_sessions.json` under the cookie `hana_staff`.
   `config.valid_session` never sees them, so no owner route can ever accept a staff cookie by mistake.
2. **White list.** `_auth_guard` lets a staff cookie through ONLY to the paths in `STAFF_PATHS` (the training API).
   A route missing from the list is refused: fail-closed, like the `chat` API token scope.
3. **The brain comes from the account, never from the request.** Every staff route reads the brain from the session's
   account; a `brain` field a staff browser sends is ignored.
4. **Disable or delete ends the sessions at once**, and every change a staff member makes is written to the security
   log with their name.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import config as cfgmod

COOKIE = "hana_staff"
SESSION_TTL = 30 * 86400
_LOCK = threading.RLock()
MAX_ACCOUNTS = 50
_USER_RE = re.compile(r"^[a-z0-9._-]{3,32}$")
_SALON_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,40}$")

# What the owner can tick for each staff member (2026-12-02, owner: "tôi sẽ là người phân quyền"). A staff member never
# grants anything: only the owner's routes write these.
PERMS = ("inbox", "reply", "groups", "teach", "chat_train", "schedule", "send_now")
PERMS_LEAD = PERMS
PERMS_MEMBER = ("inbox", "reply", "teach", "chat_train")
ROLES = ("lead", "member")
MAX_TEAMS = 30

# The parts of /salon a salon account may open (owner 2026-12-16: "nhân sự chỉ vào đăng bài tự động"). An account
# without the key `muc` opens all of them, as every salon account did before. The owner ticks them on the Staff page.
SALON_SECTIONS = ("tongquan", "lich", "hopthu", "khach", "cham", "dangbai", "web", "baocao", "caidat")
# /salon/api/<salon>/<this>[/...] -> the sections that use it. Longest first. A path in none of them is refused for an
# account that does not have every section: fail-closed, so a new route is shut until it is listed here.
_SECTION_OF = (
    ("canh-bao/xu-ly", {"tongquan"}), ("canh-bao/cai-dat", {"caidat"}), ("canh-bao/nick", {"cham"}),
    ("canh-bao/nhom", {"cham"}), ("canh-bao/zalo", {"cham"}), ("canh-bao", {"tongquan", "cham", "caidat"}),
    ("tong-quan", {"tongquan"}), ("lich", {"lich"}), ("ban", {"lich"}), ("da-nghe-het", {"lich"}), ("doc", {"lich"}),
    ("khach", {"khach"}), ("cham-khach", {"cham"}), ("dot-gui", {"cham"}), ("tu-gui", {"cham"}),
    ("ket-qua-cham", {"cham"}), ("zalo-salon", {"cham"}),
    ("trang", {"dangbai"}), ("dang-bai", {"dangbai"}), ("drive", {"dangbai"}), ("dang-drive", {"dangbai"}),
    ("web", {"web"}), ("anh", {"web", "dangbai"}), ("bao-cao", {"baocao"}), ("cai-dat", {"caidat"}),
)

# The ONLY paths a staff cookie opens (exact match). Keep this list short: each entry is a door.
STAFF_PATHS = (
    "/staff/me", "/staff/logout", "/staff/bots", "/staff/agent", "/staff/docs", "/staff/doc",
    "/staff/doc/delete", "/staff/links", "/staff/links/delete", "/staff/try",
    "/staff/groups", "/staff/inbox", "/staff/inbox/messages", "/staff/inbox/reply", "/staff/inbox/mode",
    "/staff/inbox/teach", "/staff/targets", "/staff/schedules", "/staff/schedules/save", "/staff/schedules/toggle",
    "/staff/schedules/delete", "/staff/send-now", "/staff/notices", "/staff/notices/save", "/staff/notices/delete",
    "/staff/train", "/staff/train/apply", "/staff/history",
)


def _store_path() -> Path:
    return Path(cfgmod.STATE_DIR) / ".staff.json"


def _teams_path() -> Path:
    return Path(cfgmod.STATE_DIR) / ".staff_teams.json"


def _sess_path() -> Path:
    return Path(cfgmod.STATE_DIR) / ".staff_sessions.json"


def _read(path: Path, default):
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        pass
    return default


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)


def _accounts() -> List[dict]:
    data = _read(_store_path(), [])
    return [x for x in data if isinstance(x, dict)] if isinstance(data, list) else []


def _public(a: dict) -> dict:
    out = {k: a.get(k) for k in ("id", "user", "name", "brain", "team", "role", "disabled", "created", "last_login")}
    out["salon"] = str(a.get("salon") or "")
    out["perms"] = perms_of(a)
    out["muc"] = salon_sections(a)
    return out


def clean_sections(sections: Any) -> List[str]:
    if isinstance(sections, str):
        sections = [x.strip() for x in sections.split(",")]
    return [m for m in SALON_SECTIONS if m in set(sections or [])]


def salon_sections(a: dict) -> List[str]:
    """The /salon sections this account opens. No `muc` key (accounts made before 2026-12-16) = all of them."""
    if not isinstance(a, dict) or "muc" not in a:
        return list(SALON_SECTIONS)
    return clean_sections(a.get("muc"))


def section_allowed(rest: str, sections: List[str]) -> bool:
    """May an account with these sections open /salon/api/<its salon>/<rest>?"""
    have = set(sections)
    if have >= set(SALON_SECTIONS):
        return True
    for prefix, need in _SECTION_OF:
        if rest == prefix or rest.startswith(prefix + "/") or rest.startswith(prefix + "?"):
            return bool(need & have)
    return False


def clean_perms(perms: Any) -> List[str]:
    if isinstance(perms, str):
        perms = [x.strip() for x in perms.split(",")]
    return [p for p in PERMS if p in set(perms or [])]


def perms_of(a: dict) -> List[str]:
    """The ticked permissions. An account made before teams (no `perms` key) can teach and try, as it could then."""
    if not isinstance(a, dict):
        return []
    if "perms" not in a:
        return ["teach"]
    return clean_perms(a.get("perms"))


def has_perm(a: dict, perm: str) -> bool:
    return perm in perms_of(a)


# ---- teams (owner side) ----
def _teams() -> List[dict]:
    data = _read(_teams_path(), [])
    return [x for x in data if isinstance(x, dict)] if isinstance(data, list) else []


def list_teams() -> List[dict]:
    return [dict(t) for t in _teams()]


def get_team(tid: str) -> Optional[dict]:
    return next((dict(t) for t in _teams() if t.get("id") == tid), None)


def create_team(name: str, brain: str) -> Tuple[Optional[dict], str]:
    name, brain = str(name or "").strip()[:60], str(brain or "").strip()
    if not name:
        return None, "Đặt tên cho team."
    if not brain:
        return None, "Chọn bộ não cho team."
    with _LOCK:
        items = _teams()
        if len(items) >= MAX_TEAMS:
            return None, f"Tối đa {MAX_TEAMS} team."
        t = {"id": "tm_" + secrets.token_hex(5), "name": name, "brain": brain, "bots": [], "created": time.time()}
        items.append(t)
        _write(_teams_path(), items)
    return dict(t), ""


def update_team(tid: str, *, name: Optional[str] = None, bots: Optional[List[str]] = None) -> Tuple[Optional[dict], str]:
    with _LOCK:
        items = _teams()
        t = next((x for x in items if x.get("id") == tid), None)
        if not t:
            return None, "Không tìm thấy team."
        if name is not None and str(name).strip():
            t["name"] = str(name).strip()[:60]
        if bots is not None:
            wanted = [str(b) for b in bots if str(b or "").strip()]
            # One bot belongs to one team: taking it here frees it from the team that held it.
            for o in items:
                if o is not t:
                    o["bots"] = [b for b in (o.get("bots") or []) if b not in wanted]
            t["bots"] = list(dict.fromkeys(wanted))
        _write(_teams_path(), items)
    return dict(t), ""


def delete_team(tid: str) -> bool:
    with _LOCK:
        items = _teams()
        rest = [x for x in items if x.get("id") != tid]
        if len(rest) == len(items):
            return False
        _write(_teams_path(), rest)
        accs = _accounts()
        hit = [a["id"] for a in accs if a.get("team") == tid]
        for a in accs:
            if a.get("team") == tid:
                a["team"] = ""
        _write(_store_path(), accs)
    for aid in hit:
        drop_sessions_of(aid)
    return True


def team_of(a: dict) -> Optional[dict]:
    return get_team(str((a or {}).get("team") or "")) if (a or {}).get("team") else None


def team_bots(a: dict) -> Optional[List[str]]:
    """Bot ids this staff member's team holds, or None for an account with no team (older accounts: whole brain)."""
    t = team_of(a)
    if t is None:
        return None if not (a or {}).get("team") else []
    return list(t.get("bots") or [])


def clean_salon(s: Any) -> str:
    """A salon slug (salon_booking.py), or "" for an ordinary staff account."""
    s = str(s or "").strip().lower()
    return s if _SALON_RE.match(s) else ""


def clean_user(u: Any) -> str:
    return str(u or "").strip().lower()


# ---- accounts (owner side) ----
def list_accounts() -> List[dict]:
    return [_public(a) for a in _accounts()]


def get_account(aid: str) -> Optional[dict]:
    for a in _accounts():
        if a.get("id") == aid:
            return a
    return None


def create_account(user: str, password: str, brain: str = "", name: str = "", team: str = "", role: str = "member",
                   perms: Any = None, salon: str = "", sections: Any = None) -> Tuple[Optional[dict], str]:
    user = clean_user(user)
    pw = cfgmod.clean_password(password)
    brain = str(brain or "").strip()
    team = str(team or "").strip()
    if team:
        t = get_team(team)
        if not t:
            return None, "Không tìm thấy team."
        brain = t["brain"]
    role = role if role in ROLES else "member"
    perms = clean_perms(perms) if perms is not None else list(PERMS_LEAD if role == "lead" else PERMS_MEMBER)
    if not _USER_RE.match(user):
        return None, "Tên đăng nhập 3-32 ký tự, chỉ chữ thường không dấu, số, dấu chấm, gạch ngang hoặc gạch dưới."
    if len(pw) < 8:
        return None, "Mật khẩu tối thiểu 8 ký tự."
    if not brain:
        return None, "Chọn bộ não cho nhân sự này."
    try:
        if cfgmod.username_matches(user):
            return None, "Tên này trùng tên đăng nhập của chủ, chọn tên khác."
    except Exception:  # noqa: BLE001
        pass
    with _LOCK:
        items = _accounts()
        if any(clean_user(a.get("user")) == user for a in items):
            return None, "Tên đăng nhập này đã có."
        if len(items) >= MAX_ACCOUNTS:
            return None, f"Tối đa {MAX_ACCOUNTS} tài khoản nhân sự."
        h, salt = cfgmod.hash_password(pw)
        a = {"id": "st_" + secrets.token_hex(6), "user": user, "name": str(name or "").strip()[:60] or user,
             "brain": brain, "team": team, "role": role, "perms": perms, "salon": clean_salon(salon),
             **({"muc": clean_sections(sections)} if sections is not None else {}),
             "hash": h, "salt": salt, "disabled": False, "created": time.time(), "last_login": 0}
        items.append(a)
        _write(_store_path(), items)
    return _public(a), ""


def update_account(aid: str, *, password: Optional[str] = None, disabled: Optional[bool] = None,
                   brain: Optional[str] = None, name: Optional[str] = None, team: Optional[str] = None,
                   role: Optional[str] = None, perms: Any = None,
                   salon: Optional[str] = None, sections: Any = None) -> Tuple[Optional[dict], str]:
    with _LOCK:
        items = _accounts()
        a = next((x for x in items if x.get("id") == aid), None)
        if not a:
            return None, "Không tìm thấy tài khoản."
        end_sessions = False
        if password is not None and str(password).strip():
            pw = cfgmod.clean_password(password)
            if len(pw) < 8:
                return None, "Mật khẩu tối thiểu 8 ký tự."
            a["hash"], a["salt"] = cfgmod.hash_password(pw)
            end_sessions = True
        if disabled is not None:
            a["disabled"] = bool(disabled)
            end_sessions = end_sessions or bool(disabled)
        if brain is not None and str(brain).strip() and str(brain).strip() != a.get("brain"):
            a["brain"] = str(brain).strip()
            end_sessions = True
        if name is not None and str(name).strip():
            a["name"] = str(name).strip()[:60]
        if team is not None and str(team) != str(a.get("team") or ""):
            t = get_team(str(team)) if team else None
            if team and not t:
                return None, "Không tìm thấy team."
            a["team"] = str(team or "")
            if t:
                a["brain"] = t["brain"]
            end_sessions = True
        if role is not None and role in ROLES:
            a["role"] = role
        if perms is not None:
            a["perms"] = clean_perms(perms)   # takes effect on the next request: every staff route reads it fresh
        if sections is not None:
            a["muc"] = clean_sections(sections)    # same: the guard reads the account on every request
        if salon is not None and clean_salon(salon) != str(a.get("salon") or ""):
            a["salon"] = clean_salon(salon)
            end_sessions = True
        _write(_store_path(), items)
    if end_sessions:
        drop_sessions_of(aid)
    return _public(a), ""


def delete_account(aid: str) -> bool:
    with _LOCK:
        items = _accounts()
        rest = [x for x in items if x.get("id") != aid]
        if len(rest) == len(items):
            return False
        _write(_store_path(), rest)
    drop_sessions_of(aid)
    return True


def verify(user: str, password: str) -> Optional[dict]:
    """The account for this user and password, or None. Disabled accounts never sign in."""
    u = clean_user(user)
    if not u or not cfgmod.clean_password(password):
        return None
    for a in _accounts():
        if clean_user(a.get("user")) != u or a.get("disabled"):
            continue
        for cand in dict.fromkeys((str(password), cfgmod.clean_password(password))):
            h, _ = cfgmod.hash_password(cand, a.get("salt"))
            if secrets.compare_digest(h, str(a.get("hash") or "")):
                return a
        return None
    # Spend the same time on an unknown name, so the answer time does not tell which names exist.
    cfgmod.hash_password(str(password), "0" * 32)
    return None


def touch_login(aid: str) -> None:
    with _LOCK:
        items = _accounts()
        for a in items:
            if a.get("id") == aid:
                a["last_login"] = time.time()
        _write(_store_path(), items)


# ---- sessions ----
def _sessions() -> Dict[str, dict]:
    d = _read(_sess_path(), {})
    return d if isinstance(d, dict) else {}


def new_session(aid: str) -> str:
    t = "stf_" + secrets.token_urlsafe(32)
    with _LOCK:
        s = {k: v for k, v in _sessions().items() if time.time() - float((v or {}).get("ts") or 0) < SESSION_TTL}
        s[t] = {"id": aid, "ts": time.time()}
        _write(_sess_path(), s)
    return t


def session_account(token: str) -> Optional[dict]:
    """The live, enabled account behind a staff cookie, or None."""
    if not token or not str(token).startswith("stf_"):
        return None
    e = _sessions().get(str(token))
    if not e or time.time() - float(e.get("ts") or 0) > SESSION_TTL:
        return None
    a = get_account(str(e.get("id") or ""))
    if not a or a.get("disabled"):
        return None
    return a


def drop_session(token: str) -> None:
    with _LOCK:
        s = _sessions()
        if s.pop(str(token or ""), None) is not None:
            _write(_sess_path(), s)


def drop_sessions_of(aid: str) -> None:
    with _LOCK:
        s = _sessions()
        rest = {k: v for k, v in s.items() if (v or {}).get("id") != aid}
        if len(rest) != len(s):
            _write(_sess_path(), rest)


def path_allowed(path: str, account: Optional[dict] = None) -> bool:
    """Exact white list, plus (salon account only) the salon page data and the booking API of ITS OWN salon.
    The salon slug comes from the account, so a salon account can never open another salon's book."""
    path = str(path or "")
    if path in STAFF_PATHS:
        return True
    salon = clean_salon((account or {}).get("salon"))
    if not salon:
        return False
    if ".." in path:
        return False
    sections = salon_sections(account or {})
    if path == "/salon/me":
        return True
    if path == "/lich-hen":
        return "lich" in sections
    base = f"/salon/api/{salon}/"
    return path.startswith(base) and section_allowed(path[len(base):], sections)


def inbox_allowed(path: str, account: Optional[dict]) -> bool:
    """A salon account without the Hộp thư section does not reach the inbox API, whatever chat rights it has."""
    if not path.startswith("/staff/inbox"):
        return True
    if not clean_salon((account or {}).get("salon")):
        return True
    return "hopthu" in salon_sections(account or {})


# ---- documents a staff member writes ----
DOC_DIR = "tai-lieu-bot"
_SLUG_BAD = re.compile(r"[^a-z0-9]+")


def doc_slug(title: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFD", str(title or "")).replace("đ", "d").replace("Đ", "D")
    s = "".join(c for c in s if unicodedata.category(c) != "Mn").lower()
    s = _SLUG_BAD.sub("-", s).strip("-")[:60]
    return s or "tai-lieu"


def doc_rel(slug: str) -> Optional[str]:
    """`tai-lieu-bot/<slug>.md` for a clean slug, else None (no `..`, no folders)."""
    s = str(slug or "").strip()
    if not re.match(r"^[a-z0-9][a-z0-9-]{0,59}$", s):
        return None
    return f"{DOC_DIR}/{s}.md"
