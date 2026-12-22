"""Deterministic application of change operations (produced by the LLM) to the day's inputs.

The LLM only *proposes* operations as data; this module validates and applies them,
so the planner stays predictable and testable.
"""
from __future__ import annotations

import copy
from dataclasses import replace

from .config import PERIODS, PRIORITY, PRIORITY_NAME, fmt, hm
from .models import Block, Profile, Task


def _t(v) -> int | None:
    if not v:
        return None
    try:
        return hm(str(v))
    except ValueError:
        return None


def _find(items, name):
    """Case-insensitive match: exact first, then a unique substring match."""
    n = str(name or "").strip().lower()
    if not n:
        return None
    for it in items:
        if it.name.lower() == n:
            return it
    hits = [it for it in items if n in it.name.lower() or it.name.lower() in n]
    return hits[0] if len(hits) == 1 else None


def apply_operations(ops: list[dict], tasks: list[Task], blocks: list[Block], p: Profile):
    """Returns (tasks, blocks, profile, messages, changed). Inputs are never mutated."""
    tasks, blocks = copy.deepcopy(tasks), copy.deepcopy(blocks)
    msgs: list[str] = []
    changed = False

    for d in ops:
        op = d.get("op")

        if op == "remove_commitment":
            b = _find(blocks, d.get("name"))
            if b:
                blocks.remove(b)
                msgs.append(f"Remove commitment '{b.name}'")
                changed = True
            else:
                msgs.append(f"(ignored) no commitment matches '{d.get('name')}'")

        elif op == "add_commitment":
            name = str(d.get("name") or "").strip()
            s, e = _t(d.get("start")), _t(d.get("end"))
            if name and s is not None and e is not None and e > s:
                blocks.append(Block(name, s, e))
                msgs.append(f"Add commitment '{name}' {fmt(s)}-{fmt(e)}")
                changed = True
            else:
                msgs.append("(ignored) invalid commitment")

        elif op == "remove_task":
            t = _find(tasks, d.get("name"))
            if t:
                tasks.remove(t)
                msgs.append(f"Remove task '{t.name}'")
                changed = True
            else:
                msgs.append(f"(ignored) no task matches '{d.get('name')}'")

        elif op == "add_task":
            name = str(d.get("name") or "").strip()
            try:
                dur = int(d.get("duration"))
            except (TypeError, ValueError):
                dur = 0
            if name and dur > 0:
                diff = "hard" if str(d.get("difficulty", "")).lower() == "hard" else "light"
                pref = str(d.get("preferred") or "").lower()
                tasks.append(Task(name, dur, diff, _t(d.get("deadline")),
                                  pref if pref in PERIODS else None,
                                  PRIORITY.get(str(d.get("priority") or "").lower(), 2)))
                msgs.append(f"Add task '{name}' ({dur} min, {diff})")
                changed = True
            else:
                msgs.append("(ignored) invalid task")

        elif op == "update_task":
            t = _find(tasks, d.get("name"))
            if not t:
                msgs.append(f"(ignored) no task matches '{d.get('name')}'")
                continue
            parts = []
            if "duration" in d:
                try:
                    dur = int(d["duration"])
                except (TypeError, ValueError):
                    dur = 0
                if dur > 0:
                    t.duration = dur
                    parts.append(f"{dur} min")
            if str(d.get("difficulty", "")).lower() in ("hard", "light"):
                t.difficulty = str(d["difficulty"]).lower()
                parts.append(t.difficulty)
            if "deadline" in d:
                raw = d["deadline"]
                if raw in (None, "", "null"):
                    t.deadline = None
                    parts.append("no deadline")
                elif _t(raw) is not None:
                    t.deadline = _t(raw)
                    parts.append(f"deadline {fmt(t.deadline)}")
            if "preferred" in d:
                raw = d["preferred"]
                if raw in (None, "", "null"):
                    t.preferred = None
                    parts.append("no preferred period")
                elif str(raw).lower() in PERIODS:
                    t.preferred = str(raw).lower()
                    parts.append(f"prefers {t.preferred}")
            if str(d.get("priority") or "").lower() in PRIORITY:
                t.priority = PRIORITY[str(d["priority"]).lower()]
                parts.append(f"{PRIORITY_NAME[t.priority]} priority")
            if parts:
                msgs.append(f"Update '{t.name}': " + ", ".join(parts))
                changed = True
            else:
                msgs.append(f"(ignored) nothing valid to change for '{t.name}'")

        elif op == "set_peak":
            s, e = _t(d.get("start")), _t(d.get("end"))
            if s is not None and e is not None and e > s:
                p = replace(p, peak_start=s, peak_end=e)
                msgs.append(f"Peak hours today: {fmt(s)}-{fmt(e)}")
                changed = True
            else:
                msgs.append("(ignored) invalid peak hours")

        elif op == "set_wake_sleep":
            w, s = _t(d.get("wake")), _t(d.get("sleep"))
            new_w = p.wake if w is None else w
            new_s = p.sleep if s is None else (s or 24 * 60)
            if (w is not None or s is not None) and new_w < new_s:
                p = replace(p, wake=new_w, sleep=new_s)
                msgs.append(f"Awake from {fmt(new_w)} to {fmt(new_s)}")
                changed = True
            else:
                msgs.append("(ignored) invalid wake/sleep times")

        else:
            msgs.append(f"(ignored) unknown operation '{op}'")

    return tasks, blocks, p, msgs, changed
