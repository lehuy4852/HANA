"""A scheduled job runs on the brain that made it, not on the brain the dashboard has open (2026-12-04).

    python tests/run.py schedule_runs_on_own_brain      (no network, no Claude CLI)

Owner's bug report (Hana 1.2.0): two reminders of brain TCT fired at 16:45 and 17:00 while the dashboard had brain
LÊ HUY open. Both failed with "'Hana/quy-trinh-gb/luat-chung.md' nằm ngoài bộ não đang làm việc" and the Zalo tools
of TCT's account were missing. Cause: `_apply_mcp` wrote the hub config without X-Javis-Vault, so the hub guessed
"the brain of the latest chat". Every background path (reminders, javis_task, goals, workflows) builds its engine
through `_apply_mcp(cli, mode, brain=...)`, so the brain must travel in that one config.
"""
import json
import os
import re
import tempfile
from pathlib import Path

from _paths import ROOT, SERVER  # noqa: E402,F401

_tmp = tempfile.mkdtemp(prefix="hana-sched-brain-")
os.environ.setdefault("JAVIS_STATE_DIR", _tmp)

import mcp_hub   # noqa: E402

_fails = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        _fails.append(name)


brain_a = Path(_tmp) / "brains" / "TCT"
brain_b = Path(_tmp) / "brains" / "LE-HUY"
for b in (brain_a, brain_b):
    (b / "Hana").mkdir(parents=True, exist_ok=True)

mcp_hub._has_connections = lambda: True       # the config is written only when a connection is on

pa = mcp_hub.claude_config_path("auto", vault_root=str(brain_a))
pb = mcp_hub.claude_config_path("auto", vault_root=str(brain_b))
ha = json.loads(Path(pa).read_text(encoding="utf-8"))["mcpServers"]["javis"]["headers"]
hb = json.loads(Path(pb).read_text(encoding="utf-8"))["mcpServers"]["javis"]["headers"]
check("config of brain A names brain A", ha.get("X-Javis-Vault") == str(brain_a.resolve()))
check("config of brain B names brain B", hb.get("X-Javis-Vault") == str(brain_b.resolve()))
check("two brains write two files (parallel runs never share a header)", pa != pb)

# The hub takes the named brain even when another brain had the latest chat.
mcp_hub._brain_dang_mo = lambda: (str(brain_b.resolve()), "phien")
root, source, broken = mcp_hub.resolve_vault(ha["X-Javis-Vault"])
check("hub runs on the brain in the header, not the open one", root == str(brain_a.resolve()))
check("and says it came from the header (no 'guessed brain' note)", source == "header" and not broken)

# Structural pin: `_apply_mcp` passes the run's brain into the hub config.
src = (Path(SERVER) / "main.py").read_text(encoding="utf-8")
body = src[src.index("def _apply_mcp("):]
body = body[:body.index("\ndef ", 10)]
check("_apply_mcp writes the hub config WITH the run's brain",
      re.search(r"claude_config_path\(mode,\s*vault_root=cli\.javis_vault\)", body) is not None)
check("_apply_mcp sets javis_vault from the brain argument", "cli.javis_vault = _brain_root(brain)" in body)

if _fails:
    raise SystemExit(f"{len(_fails)} check(s) failed")
print("all ok")
