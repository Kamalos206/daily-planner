"""LLM layer (Google Gemini, free tier): free text -> tasks, and plan explanations.

Standard library only (urllib), so no pip install is needed.
Environment variables:
    GEMINI_API_KEY   your key from Google AI Studio (required for this layer)
    GEMINI_MODEL     optional model name override (default below)
    GEMINI_TIMEOUT   optional seconds to wait for a reply (default 60)
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

from .config import LONG_BREAK, MAX_STREAK, PERIODS, PRIORITY, PRIORITY_NAME, fmt, hm
from .models import Block, Plan, Profile, Task
from .utility import fatigue_excess

DEFAULT_MODEL = "gemini-3.5-flash-lite"
URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

PARSE_PROMPT = """You convert a person's description of their day into JSON.
Return ONLY a JSON object with exactly this shape:
{"tasks": [{"name": str, "duration": int (minutes), "difficulty": "hard" or "light",
            "deadline": "HH:MM" or null, "preferred": "morning" or "afternoon" or "evening" or null,
            "priority": "low" or "normal" or "high"}],
 "commitments": [{"name": str, "start": "HH:MM", "end": "HH:MM"}]}
Rules:
- "tasks" are flexible things to schedule. "commitments" are fixed-time events (classes, appointments).
- difficulty is "hard" for demanding mental work (studying, coding, writing, exams), otherwise "light".
- Use 24-hour HH:MM. If no duration is given, guess a reasonable one.
- Use null when a deadline or preferred period is not mentioned.
- priority is "high" for tasks described as important or urgent, "low" for optional or
  if-time-permits tasks, otherwise "normal".
Description:
"""


class LLMError(Exception):
    """Any failure of the LLM layer (missing key, network, bad response)."""


def available() -> bool:
    return bool(os.environ.get("GEMINI_API_KEY"))


def _call(prompt: str, as_json: bool, timeout: int | None = None) -> str:
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise LLMError("GEMINI_API_KEY is not set.")
    model = os.environ.get("GEMINI_MODEL", DEFAULT_MODEL)
    if timeout is None:
        try:
            timeout = int(os.environ.get("GEMINI_TIMEOUT", "60"))
        except ValueError:
            timeout = 60
    body: dict = {"contents": [{"parts": [{"text": prompt}]}]}
    if as_json:
        body["generationConfig"] = {"responseMimeType": "application/json", "temperature": 0}
    payload = json.dumps(body).encode("utf-8")

    for attempt in range(2):                         # one automatic retry
        req = urllib.request.Request(
            URL.format(model=model), data=payload, method="POST",
            headers={"Content-Type": "application/json", "x-goog-api-key": key})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            parts = data["candidates"][0]["content"]["parts"]
            return "".join(p.get("text", "") for p in parts)
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 503) and attempt == 0:
                time.sleep(3)
                continue
            raise LLMError(f"API error {e.code}: check your key, the model name '{model}', "
                           "or the free-tier rate limit.") from e
        except OSError as e:                         # timeouts, DNS, connection resets
            if attempt == 0:
                continue
            raise LLMError(f"Network error after retry ({e}). "
                           "Try the diagnostic: python check_gemini.py") from e
        except (KeyError, IndexError, TypeError, ValueError) as e:
            raise LLMError("Unexpected response from the API.") from e
    raise LLMError("Unreachable")


# ----------------------------------------------------------------- parsing
def _load_json(raw: str):
    raw = raw.strip()
    if raw.startswith("```"):                       # strip ```json fences if present
        raw = raw.strip("`").strip()
        if raw.lower().startswith("json"):
            raw = raw[4:]
    try:
        return json.loads(raw)
    except ValueError as e:
        raise LLMError("The model did not return valid JSON.") from e


def _time(v) -> int | None:
    if not v:
        return None
    try:
        return hm(str(v))
    except ValueError:
        return None


def parse_day(text: str) -> tuple[list[Task], list[Block]]:
    """Free text -> (tasks, fixed commitments). Every field is validated."""
    data = _load_json(_call(PARSE_PROMPT + text, as_json=True))
    if not isinstance(data, dict):
        raise LLMError("Unexpected JSON structure.")

    tasks: list[Task] = []
    for d in data.get("tasks") or []:
        try:
            name, dur = str(d["name"]).strip(), int(d["duration"])
        except (KeyError, TypeError, ValueError):
            continue                                 # skip malformed entries
        if not name or dur <= 0:
            continue
        diff = "hard" if str(d.get("difficulty", "")).lower() == "hard" else "light"
        pref = str(d.get("preferred") or "").lower()
        tasks.append(Task(name, dur, diff, _time(d.get("deadline")),
                          pref if pref in PERIODS else None,
                          PRIORITY.get(str(d.get("priority") or "").lower(), 2)))

    blocks: list[Block] = []
    for d in data.get("commitments") or []:
        if not isinstance(d, dict):
            continue
        s, e = _time(d.get("start")), _time(d.get("end"))
        if s is not None and e is not None and e > s:
            blocks.append(Block(str(d.get("name") or "Commitment").strip(), s, e))
    return tasks, blocks


# ------------------------------------------------------------- explanation
def _peak_overlap(start: int, end: int, p: Profile) -> int:
    return max(0, min(end, p.peak_end) - max(start, p.peak_start))


def plan_facts(plan: Plan, tasks: list[Task], blocks: list[Block], p: Profile) -> list[str]:
    """Verified facts computed in Python. The LLM may only talk about these."""
    start = {id(t): s for t, s in plan}
    facts: list[str] = []
    for t in tasks:
        if id(t) not in start:
            facts.append(f"'{t.name}' ({t.difficulty}, {t.duration} min, "
                         f"{PRIORITY_NAME.get(t.priority, 'normal')} priority) did NOT fit in the day.")
            continue
        s = start[id(t)]
        e = s + t.duration
        parts = [f"'{t.name}' ({t.difficulty}) is scheduled {fmt(s)}-{fmt(e)}"]
        if t.difficulty == "hard":
            parts.append(f"{_peak_overlap(s, e, p)} of its {t.duration} min fall inside peak hours")
        if t.deadline is not None:
            parts.append(f"its deadline {fmt(t.deadline)} " + ("is met" if e <= t.deadline else "is MISSED"))
        else:
            parts.append("it has no deadline")
        if t.preferred in PERIODS:
            lo, hi = PERIODS[t.preferred]
            parts.append(f"its preferred period '{t.preferred}' "
                         + ("is respected" if lo <= s < hi else "is NOT respected"))
        facts.append("; ".join(parts) + ".")
    for b in blocks:
        inside = _peak_overlap(b.start, b.end, p)
        if inside:
            facts.append(f"Fixed commitment '{b.name}' ({fmt(b.start)}-{fmt(b.end)}) "
                         f"occupies {inside} min of the peak hours.")
    excess = fatigue_excess([(s, s + t.duration) for t, s in plan if t.difficulty == "hard"])
    if excess:
        facts.append(f"Hard work is bunched up: {excess} min exceed the {MAX_STREAK}-min limit "
                     f"of hard work without a {LONG_BREAK}-min break.")
    return facts


def explain_plan(plan: Plan, tasks: list[Task], blocks: list[Block],
                 p: Profile, u: float) -> str:
    facts = plan_facts(plan, tasks, blocks, p)
    prompt = (
        "You explain a daily plan to its owner. Use ONLY the verified facts below.\n"
        f"Peak focus hours: {fmt(p.peak_start)}-{fmt(p.peak_end)}. Plan score: {u:.2f} out of 1.\n"
        "Verified facts:\n" + "\n".join(f"- {f}" for f in facts) + "\n"
        "Write 3 or 4 short sentences. Rules: state plainly when a hard task is only partly "
        "inside peak hours (give the numbers); say if any deadline is missed or any preference "
        "is not respected; never say 'maximizing' or 'optimal' unless every hard task is fully "
        "inside peak hours; do not mention sleep, rest, recovery, energy, or anything that is "
        "not in the facts; do not invent times; never give a deadline, preference or reason "
        "to a task unless its fact states it."
    )
    return _call(prompt, as_json=False).strip()


# ---------------------------------------------------------------- replanning
CHANGE_RULES = """You update a daily plan according to a change request.
Return ONLY JSON: {"operations": [ ... ]} using these operations:
{"op": "remove_commitment", "name": str}
{"op": "add_commitment", "name": str, "start": "HH:MM", "end": "HH:MM"}
{"op": "remove_task", "name": str}
{"op": "add_task", "name": str, "duration": int (minutes), "difficulty": "hard" or "light",
 "deadline": "HH:MM" or null, "preferred": "morning" or "afternoon" or "evening" or null,
 "priority": "low" or "normal" or "high"}
{"op": "update_task", "name": str, plus ONLY the fields that change:
 "duration", "difficulty", "deadline" (null removes it), "preferred" (null removes it),
 "priority"}
{"op": "set_peak", "start": "HH:MM", "end": "HH:MM"}
{"op": "set_wake_sleep", "wake": "HH:MM" (optional), "sleep": "HH:MM" (optional)}
Rules:
- Use names exactly as they appear in the current state. Use 24-hour times.
- Return {"operations": []} if the request changes nothing. Never invent changes.
Request:
"""


def interpret_change(request: str, tasks: list[Task], blocks: list[Block],
                     p: Profile) -> list[dict]:
    """Free-text change request -> list of operation dicts (validated later by replan)."""
    state = {
        "tasks": [{"name": t.name, "duration": t.duration, "difficulty": t.difficulty,
                   "deadline": fmt(t.deadline) if t.deadline is not None else None,
                   "preferred": t.preferred,
                   "priority": PRIORITY_NAME.get(t.priority, "normal")} for t in tasks],
        "commitments": [{"name": b.name, "start": fmt(b.start), "end": fmt(b.end)}
                        for b in blocks],
        "peak": {"start": fmt(p.peak_start), "end": fmt(p.peak_end)},
        "wake": fmt(p.wake),
        "sleep": fmt(p.sleep),
    }
    prompt = "Current state (JSON):\n" + json.dumps(state) + "\n" + CHANGE_RULES + request
    data = _load_json(_call(prompt, as_json=True))
    ops = data.get("operations") if isinstance(data, dict) else None
    if not isinstance(ops, list):
        raise LLMError("Unexpected JSON structure.")
    return [d for d in ops if isinstance(d, dict)]
