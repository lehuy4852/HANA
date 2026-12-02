"""Usage per assistant: each session file's tokens land on the assistant whose conversation owns that thread (2026-12-02).

    python tests/run.py usage_by_assistant      (no network)
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import sqlite3
import sys
import tempfile
from datetime import date

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-usage-asst-test-")

import usage_index as ui   # noqa: E402

_fails = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        _fails.append(name)


A, B, C, D, E, F = ("aaaaaaaa-0000-0000-0000-00000000000%d" % i for i in range(1, 7))
db = sqlite3.connect(str(ui._conversations_db()))
db.executescript("""
CREATE TABLE sessions (id TEXT PRIMARY KEY, cli_session_id TEXT, codex_thread_id TEXT, channel TEXT);
CREATE TABLE cli_session_history (cli_session_id TEXT PRIMARY KEY, session_id TEXT, bound_at REAL);
""")
db.executemany("INSERT INTO sessions VALUES (?,?,?,?)", [
    ("s1", A, None, "agent:duyen"),          # chat with Duyên
    ("s2", B, None, "bot:tro-ly-zalo"),      # chatbot whose Agent is Trà
    ("s3", C, None, "web"),                  # owner's main chat
    ("s4", None, D, "agent:huy"),            # Codex thread of an assistant chat
    ("s5", "zzzzzzzz-0000-0000-0000-000000000099", None, "agent:duyen"),
])
db.execute("INSERT INTO cli_session_history VALUES (?,?,?)", (E, "s5", 0))   # an older thread of Duyên's chat
db.commit()
db.close()

today = date(2026, 12, 2)
conn = ui._connect()
conn.execute("DELETE FROM file_daily")


def row(path, inp, activity="chat", model="claude-sonnet-4-5"):
    conn.execute("INSERT INTO file_daily(path,day,provider,source,activity,model,project,input,output,cache_read,"
                 "cache_create,turns) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                 (path, "2026-12-01", "claude", "javis", activity, model, "p", inp, 0, 0, 0, 1))


row(f"/h/.claude/projects/x/{A}.jsonl", 1000)
row(f"/h/.claude/projects/x/{A}/subagents/agent-1.jsonl", 500)       # sub-agent under Duyên's session folder
row(f"/h/.claude/projects/x/{E}.jsonl", 250)                          # older thread of Duyên's chat
row(f"/h/.claude/projects/x/{B}.jsonl", 2000)
row(f"/h/.claude/projects/x/{C}.jsonl", 300)
row(f"/h/.codex/sessions/2026/12/01/rollout-2026-12-01T10-00-00-{D}.jsonl", 400)
row(f"/h/.claude/projects/x/{F}.jsonl", 700, activity="background")   # no conversation, background
row("/state/usage-events.jsonl", 50)                                   # no session at all
conn.commit()
conn.close()

d = ui.by_assistant("this_month", bot_agent=lambda s: {"tro-ly-zalo": "tra"}.get(s, ""), today=today)
got = {r["key"]: r["tokens"] for r in d["rows"]}
print(got)
check("Duyên: own chat + sub-agent + older thread", got.get("agent:duyen") == 1750)
check("Trà: the chatbot she is the brain of", got.get("agent:tra") == 2000)
check("Huy: Codex thread", got.get("agent:huy") == 400)
check("owner's main chat", got.get("core") == 300)
check("background not tied to an assistant", got.get("background") == 700)
check("unattributed lines kept, not dropped", got.get("other") == 50)
check("totals add up", d["total_tokens"] == 1750 + 2000 + 400 + 300 + 700 + 50)
check("days in period", d["days"] == 2)
check("costs computed", all(r["cost"] >= 0 for r in d["rows"]) and d["total_cost"] > 0)
d2 = ui.by_assistant("this_month", bot_agent=lambda s: "", today=today)
check("a bot with no Agent keeps its own row", {r["key"] for r in d2["rows"]} >= {"bot:tro-ly-zalo"})

print(f"\n{len(_fails)} lỗi" if _fails else "\nTẤT CẢ OK")
sys.exit(1 if _fails else 0)
