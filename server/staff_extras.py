"""Scheduled messages and temporary notices for staff teams (2026-12-02, owner).

Scheduled messages send EXACTLY the text a staff member wrote (no model in the loop) into conversations their team's bot
already holds in the inbox, once or every week. Temporary notices are documents with an end date: the bot reads them
until that day, then they are taken off the assistant by the sweeper.

Kept apart from main.py on purpose: the timing rules (next run, weekly days, the time zone) are plain functions with
tests, and the sending itself is given in by the caller (`run_due(send=...)`), so nothing here talks to a channel.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

import config as cfgmod

_LOCK = threading.RLock()
MAX_TARGETS = 10          # per schedule: more than this many chats in one go looks like spam to Zalo
MAX_SCHEDULES = 200
GAP_S = 4                 # seconds between two sends of one run
LOG_KEEP = 40
_TIME_RE = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


def _tz():
    try:
        import localefmt
        return localefmt.tz()
    except Exception:  # noqa: BLE001
        return None


def _path(name: str) -> Path:
    return Path(cfgmod.STATE_DIR) / name


def _read(name: str) -> list:
    try:
        p = _path(name)
        if p.exists():
            d = json.loads(p.read_text(encoding="utf-8"))
            return [x for x in d if isinstance(x, dict)] if isinstance(d, list) else []
    except Exception:  # noqa: BLE001
        pass
    return []


def _write(name: str, data: list) -> None:
    p = _path(name)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


# ---------------------------------------------------------------- schedules
SCHED = ".staff_schedules.json"


def next_run(s: dict, now: Optional[float] = None) -> float:
    """Epoch of the next send, 0 when there is none (a one-off already sent or in the past, a paused one)."""
    now = time.time() if now is None else now
    if not s.get("enabled", True):
        return 0.0
    if s.get("kind") == "once":
        at = float(s.get("at") or 0)
        return at if at > float(s.get("last_run") or 0) and not s.get("done") else 0.0
    m = _TIME_RE.match(str(s.get("time") or ""))
    days = sorted({int(d) for d in (s.get("days") or []) if str(d).isdigit() and 0 <= int(d) <= 6})
    if not m or not days:
        return 0.0
    tz = _tz()
    base = datetime.fromtimestamp(now, tz)
    skip = set(s.get("skip_dates") or [])
    for add in range(0, 15):
        d = base + timedelta(days=add)
        if d.weekday() not in days:
            continue
        cand = d.replace(hour=int(m.group(1)), minute=int(m.group(2)), second=0, microsecond=0)
        if cand.timestamp() <= now or cand.strftime("%Y-%m-%d") in skip:
            continue
        if cand.timestamp() <= float(s.get("last_run") or 0):
            continue
        return cand.timestamp()
    return 0.0


def clean_schedule(data: dict) -> Tuple[Optional[dict], str]:
    text = str(data.get("text") or "").strip()
    if not text:
        return None, "Cần có nội dung tin nhắn."
    if len(text) > 2000:
        return None, "Tin nhắn tối đa 2.000 ký tự."
    targets = []
    for x in (data.get("targets") or []):
        try:
            v = int(x)
        except (TypeError, ValueError):
            continue
        if v not in targets:
            targets.append(v)
    if not targets:
        return None, "Chọn ít nhất một nhóm hoặc người nhận."
    if len(targets) > MAX_TARGETS:
        return None, f"Mỗi lịch gửi tối đa {MAX_TARGETS} nơi nhận, để Zalo không coi là spam."
    kind = "once" if data.get("kind") == "once" else "weekly"
    out = {"text": text, "targets": targets, "kind": kind}
    if kind == "once":
        try:
            at = float(data.get("at") or 0)
        except (TypeError, ValueError):
            at = 0
        if at <= time.time() - 60:
            return None, "Chọn ngày giờ gửi ở tương lai."
        out["at"] = at
    else:
        t = str(data.get("time") or "").strip()
        if not _TIME_RE.match(t):
            return None, "Giờ gửi dạng HH:MM, ví dụ 19:00."
        days = sorted({int(d) for d in (data.get("days") or []) if str(d).isdigit() and 0 <= int(d) <= 6})
        if not days:
            return None, "Chọn ít nhất một thứ trong tuần."
        out["time"], out["days"] = t, days
    return out, ""


def list_schedules(bot_ids: Optional[List[str]] = None) -> List[dict]:
    items = _read(SCHED)
    if bot_ids is not None:
        items = [s for s in items if s.get("bot_id") in bot_ids]
    for s in items:
        s["next_run"] = next_run(s)
    return items


def get_schedule(sid: str) -> Optional[dict]:
    return next((s for s in _read(SCHED) if s.get("id") == sid), None)


def save_schedule(bot_id: str, data: dict, by: str, sid: str = "") -> Tuple[Optional[dict], str]:
    clean, err = clean_schedule(data)
    if err:
        return None, err
    with _LOCK:
        items = _read(SCHED)
        if sid:
            s = next((x for x in items if x.get("id") == sid and x.get("bot_id") == bot_id), None)
            if not s:
                return None, "Không tìm thấy lịch."
            for k in ("at", "time", "days", "done"):
                s.pop(k, None)
            s.update(clean)
            s["edited_by"], s["edited"] = by, time.time()
        else:
            if len(items) >= MAX_SCHEDULES:
                return None, f"Tối đa {MAX_SCHEDULES} lịch."
            s = {"id": "sc_" + secrets.token_hex(5), "bot_id": bot_id, "enabled": True, "by": by,
                 "created": time.time(), "last_run": 0, "log": [], **clean}
            items.append(s)
        _write(SCHED, items)
    s = dict(s)
    s["next_run"] = next_run(s)
    return s, ""


def toggle_schedule(sid: str, bot_id: str, enabled: bool) -> bool:
    with _LOCK:
        items = _read(SCHED)
        s = next((x for x in items if x.get("id") == sid and x.get("bot_id") == bot_id), None)
        if not s:
            return False
        s["enabled"] = bool(enabled)
        _write(SCHED, items)
    return True


def skip_date(sid: str, bot_id: str, day: str) -> bool:
    """Skip one date of a weekly schedule (a holiday), keep the rest."""
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", str(day or "")):
        return False
    with _LOCK:
        items = _read(SCHED)
        s = next((x for x in items if x.get("id") == sid and x.get("bot_id") == bot_id), None)
        if not s:
            return False
        s["skip_dates"] = sorted(set(s.get("skip_dates") or []) | {day})[-30:]
        _write(SCHED, items)
    return True


def delete_schedule(sid: str, bot_id: str) -> bool:
    with _LOCK:
        items = _read(SCHED)
        rest = [x for x in items if not (x.get("id") == sid and x.get("bot_id") == bot_id)]
        if len(rest) == len(items):
            return False
        _write(SCHED, rest)
    return True


def due(now: Optional[float] = None) -> List[dict]:
    """Schedules whose next send time has come (within the last 30 minutes: a server that was down longer skips it)."""
    now = time.time() if now is None else now
    out = []
    for s in _read(SCHED):
        if not s.get("enabled", True):
            continue
        t = _due_time(s, now)
        if t and now - 1800 <= t <= now:
            out.append(s)
    return out


def _due_time(s: dict, now: float) -> float:
    """The latest send time at or before `now` that has not run yet."""
    last = float(s.get("last_run") or 0)
    if s.get("kind") == "once":
        at = float(s.get("at") or 0)
        return at if (at <= now and at > last and not s.get("done")) else 0.0
    m = _TIME_RE.match(str(s.get("time") or ""))
    days = {int(d) for d in (s.get("days") or [])}
    if not m:
        return 0.0
    base = datetime.fromtimestamp(now, _tz())
    skip = set(s.get("skip_dates") or [])
    for back in range(0, 2):
        d = base - timedelta(days=back)
        cand = d.replace(hour=int(m.group(1)), minute=int(m.group(2)), second=0, microsecond=0)
        if d.weekday() in days and cand.timestamp() <= now and cand.timestamp() > last \
                and cand.strftime("%Y-%m-%d") not in skip:
            return cand.timestamp()
    return 0.0


def mark_run(sid: str, results: List[dict], now: Optional[float] = None) -> None:
    now = time.time() if now is None else now
    with _LOCK:
        items = _read(SCHED)
        s = next((x for x in items if x.get("id") == sid), None)
        if not s:
            return
        s["last_run"] = now
        if s.get("kind") == "once":
            s["done"] = True
        s["log"] = (list(s.get("log") or []) + [{"ts": now, **r} for r in results])[-LOG_KEEP:]
        _write(SCHED, items)


async def run_due(send: Callable[[dict, int], Awaitable[Tuple[bool, str]]], now: Optional[float] = None,
                  sleep=None) -> int:
    """Send every schedule that is due. `send(schedule, conversation_id) -> (ok, error)`. Returns messages sent."""
    import asyncio
    sleep = sleep or asyncio.sleep
    n = 0
    for s in due(now):
        mark_run(s["id"], [], now)   # mark first: a crash halfway must not send the same message again next tick
        results = []
        for i, cid in enumerate(s.get("targets") or []):
            if i:
                await sleep(GAP_S)
            try:
                ok, err = await send(s, int(cid))
            except Exception as e:  # noqa: BLE001
                ok, err = False, f"{type(e).__name__}: {str(e)[:120]}"
            results.append({"conv": int(cid), "ok": bool(ok), "err": str(err or "")[:200]})
            n += 1 if ok else 0
        with _LOCK:
            items = _read(SCHED)
            x = next((y for y in items if y.get("id") == s["id"]), None)
            if x is not None:
                x["log"] = (list(x.get("log") or []) + [{"ts": time.time(), **r} for r in results])[-LOG_KEEP:]
                _write(SCHED, items)
    return n


# ---------------------------------------------------------------- temporary notices
NOTICES = ".staff_notices.json"


def list_notices(bot_ids: Optional[List[str]] = None) -> List[dict]:
    items = _read(NOTICES)
    return [n for n in items if bot_ids is None or n.get("bot_id") in bot_ids]


def add_notice(bot_id: str, slug: str, title: str, until: str, by: str) -> dict:
    n = {"id": "nt_" + secrets.token_hex(5), "bot_id": bot_id, "slug": slug, "title": title, "until": until,
         "by": by, "created": time.time()}
    with _LOCK:
        items = [x for x in _read(NOTICES) if not (x.get("bot_id") == bot_id and x.get("slug") == slug)]
        items.append(n)
        _write(NOTICES, items)
    return n


def drop_notice(bot_id: str, slug: str) -> Optional[dict]:
    with _LOCK:
        items = _read(NOTICES)
        hit = next((x for x in items if x.get("bot_id") == bot_id and x.get("slug") == slug), None)
        if hit:
            _write(NOTICES, [x for x in items if x is not hit])
    return hit


def expired_notices(today: Optional[str] = None) -> List[dict]:
    """Notices whose last day is before today (the end date itself still counts)."""
    if today is None:
        today = datetime.fromtimestamp(time.time(), _tz()).strftime("%Y-%m-%d")
    return [n for n in _read(NOTICES) if str(n.get("until") or "9999") < today]
