"""Helpers for the graphical interface. No Streamlit here, so they are easy to test.

They convert between what the screen shows (tables with clock times and words)
and what the planner uses (Task / Block objects with minutes), and run the planner.
"""
from __future__ import annotations

import datetime as dt
import html
from collections import Counter

from .config import PERIODS, PRIORITY, PRIORITY_NAME, fmt, hm
from .models import Block, Profile, Task
from .scheduler import best_plan
from .splitting import split_tasks

TYPE_COLORS = {"hard": "#4F46E5", "light": "#0EA5A4", "fixed": "#64748B"}
TYPE_LABELS = {"hard": "Hard", "light": "Light", "fixed": "Fixed"}
TASK_COLS = ["Task", "Minutes", "Type", "Deadline", "Prefers", "Priority"]
BLOCK_COLS = ["Commitment", "Start", "End"]


# ------------------------------------------------------------------ small helpers
def _blank(v) -> bool:
    """True for None, empty text, NaN, NaT and pandas' NA."""
    return v is None or str(v).strip().lower() in ("", "nan", "nat", "none", "<na>")


def _text(v) -> str:
    return "" if _blank(v) else str(v).strip().lower()


def to_minutes(v) -> int | None:
    """datetime.time or 'HH:MM' text -> minutes since midnight (None if blank)."""
    if _blank(v):
        return None
    if isinstance(v, (dt.time, dt.datetime)):
        return v.hour * 60 + v.minute
    return hm(str(v).strip())


def to_time(m: int) -> dt.time:
    """Minutes since midnight -> datetime.time (clamped to 00:00-23:59)."""
    m = max(0, min(int(m), 24 * 60 - 1))
    return dt.time(m // 60, m % 60)


# ------------------------------------------------------------ objects <-> table rows
def tasks_to_rows(tasks: list[Task]) -> list[dict]:
    return [{"Task": t.name, "Minutes": t.duration, "Type": t.difficulty,
             "Deadline": to_time(t.deadline) if t.deadline is not None else None,
             "Prefers": t.preferred, "Priority": PRIORITY_NAME.get(t.priority, "normal")}
            for t in tasks]


def blocks_to_rows(blocks: list[Block]) -> list[dict]:
    return [{"Commitment": b.name, "Start": to_time(b.start), "End": to_time(b.end)} for b in blocks]


def rows_to_tasks(rows: list[dict]) -> tuple[list[Task], list[str]]:
    """Table rows -> (valid tasks, error messages). Completely empty rows are ignored."""
    tasks, errors = [], []
    for i, r in enumerate(rows, 1):
        if all(_blank(r.get(c)) for c in TASK_COLS):
            continue
        name = "" if _blank(r.get("Task")) else str(r["Task"]).strip()
        if not name:
            errors.append(f"Task row {i}: the name is missing.")
            continue
        try:
            minutes = int(float(r.get("Minutes")))
        except (TypeError, ValueError):
            minutes = 0
        if minutes <= 0:
            errors.append(f"Task '{name}': minutes must be a positive number.")
            continue
        kind = _text(r.get("Type"))
        kind = kind if kind in ("hard", "light") else "light"
        try:
            deadline = to_minutes(r.get("Deadline"))
        except ValueError:
            errors.append(f"Task '{name}': the deadline is not a valid time.")
            continue
        pref = _text(r.get("Prefers"))
        prio = PRIORITY.get(_text(r.get("Priority")), 2)
        tasks.append(Task(name, minutes, kind, deadline, pref if pref in PERIODS else None, prio))
    return tasks, errors


def rows_to_blocks(rows: list[dict]) -> tuple[list[Block], list[str]]:
    blocks, errors = [], []
    for i, r in enumerate(rows, 1):
        if all(_blank(r.get(c)) for c in BLOCK_COLS):
            continue
        name = "" if _blank(r.get("Commitment")) else str(r["Commitment"]).strip()
        try:
            start, end = to_minutes(r.get("Start")), to_minutes(r.get("End"))
        except ValueError:
            start = end = None
        if not name or start is None or end is None:
            errors.append(f"Commitment row {i}: name, start and end are all needed.")
        elif end <= start:
            errors.append(f"Commitment '{name}': the end must be after the start.")
        else:
            blocks.append(Block(name, start, end))
    return blocks, errors


def example_day() -> tuple[list[Task], list[Block]]:
    tasks = [Task("Study graph theory", 120, "hard", hm("18:00"), None, 3),
             Task("Write report", 90, "hard"),
             Task("Emails", 30, "light"),
             Task("Gym", 60, "light", None, "evening", 1)]
    return tasks, [Block("Lecture", hm("09:00"), hm("10:30"))]


# --------------------------------------------------------------------- planning
def plan_day(tasks: list[Task], blocks: list[Block], p: Profile, n: int = 2000, seed: int = 0) -> dict:
    """Split long tasks, find the best plan, and prepare everything the screen needs."""
    work, notes = split_tasks(tasks)
    plan, u = best_plan(work, p, n=n, seed=seed, blocks=blocks)

    items = [(s, s + t.duration, t.name, t.difficulty) for t, s in plan]
    items += [(b.start, b.end, b.name, "fixed") for b in blocks]
    items.sort()
    counts = Counter(name for _, _, name, _ in items)
    rows = []
    for s, e, name, kind in items:                  # unique labels, so bars never share a line
        label = name if counts[name] == 1 else f"{name} ({fmt(s)})"
        rows.append({"Time": f"{fmt(s)}-{fmt(e)}", "Item": label, "Type": kind, "start": s, "end": e})

    placed = {id(t) for t, _ in plan}
    hard_min = sum(t.duration for t, _ in plan if t.difficulty == "hard")
    in_peak = sum(max(0, min(s + t.duration, p.peak_end) - max(s, p.peak_start))
                  for t, s in plan if t.difficulty == "hard")
    return {"work": work, "plan": plan, "u": u, "notes": notes, "rows": rows,
            "left": [t.name for t in work if id(t) not in placed],
            "hard_minutes": hard_min, "peak_minutes": in_peak,
            "blocks": blocks, "profile": p}


def plan_state_update(result: dict) -> dict:
    """What to store in the learner's state so the Feedback tab can rate this plan later."""
    p = result["profile"]
    return {"wake": p.wake, "sleep": p.sleep, "peak_len": p.peak_end - p.peak_start,
            "last_plan": [{"name": t.name, "start": s, "duration": t.duration,
                           "difficulty": t.difficulty} for t, s in result["plan"]]}


def _duration(r: dict) -> str:
    """'45 min' / '1h 30m' for a row that has start and end minutes (empty text otherwise)."""
    try:
        minutes = int(r["end"]) - int(r["start"])
    except (KeyError, TypeError, ValueError):
        return ""
    if minutes <= 0:
        return ""
    h, m = divmod(minutes, 60)
    return f"{h}h {m:02d}m" if h and m else (f"{h}h" if h else f"{m} min")


def agenda_html(rows: list[dict]) -> str:
    """The plan as a list of styled rows (HTML). Every text is escaped, because task names are user input."""
    items = []
    for r in rows:
        kind = r["Type"] if r["Type"] in TYPE_COLORS else "light"
        color = TYPE_COLORS[kind]
        dur = _duration(r)
        dur_html = f'<div class="agenda-dur">{dur}</div>' if dur else ""
        items.append(
            f'<div class="agenda-row" style="--c:{color}">'
            f'<div class="agenda-time">{html.escape(str(r["Time"]))}</div>'
            '<div class="agenda-dot"></div>'
            f'<div class="agenda-name">{html.escape(str(r["Item"]))}</div>'
            f'{dur_html}'
            f'<div class="pill" style="background:{color}1F;color:{color}">{TYPE_LABELS[kind]}</div>'
            '</div>')
    return '<div class="agenda">' + "".join(items) + "</div>"
