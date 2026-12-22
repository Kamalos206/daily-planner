"""Learner: updates estimated peak hours from daily feedback."""
from __future__ import annotations

import json
import math
from pathlib import Path

from .config import fmt, hm


STATE_FILE = Path(__file__).resolve().parent.parent / "data" / "learner_state.json"
ALPHA = 0.3      # learning rate of the moving average
NEUTRAL = 3.0    # prior productivity (scale 1-5) for hours with no feedback yet
EXPLORE = 1.0    # weight of the exploration bonus (0 = never explore)


def load_state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text())
    except (OSError, ValueError):
        return {}


def save_state(state: dict) -> None:
    STATE_FILE.parent.mkdir(exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=2))


def update_estimates(state: dict, rows: list[dict], ratings: list) -> None:
    """est[h] <- (1 - ALPHA) * est[h] + ALPHA * rating, for each hour of a rated hard task."""
    est = state.setdefault("hour_est", {})
    cnt = state.setdefault("hour_n", {})
    for row, r in zip(rows, ratings):
        if r is None or row["difficulty"] != "hard":
            continue
        first = row["start"] // 60
        last = (row["start"] + row["duration"] - 1) // 60
        for h in range(first, last + 1):
            key = str(h)
            n_old = cnt.get(key, 1 if key in est else 0)    # old state files: assume 1 rating
            old = est.get(key, NEUTRAL)
            est[key] = round((1 - ALPHA) * old + ALPHA * r, 3)
            cnt[key] = n_old + 1


def hour_score(state: dict, h: int, explore: bool = True) -> float:
    """Estimated productivity of hour h, plus an exploration bonus (UCB-style).

    score(h) = est[h] + EXPLORE / sqrt(n[h] + 1)   (n = number of ratings of that hour)
    Rarely-tested hours get a large bonus, so the agent eventually tries them."""
    key = str(h)
    est = state.get("hour_est", {})
    value = est.get(key, NEUTRAL)
    if not explore:
        return value
    n = state.get("hour_n", {}).get(key, 1 if key in est else 0)   # old state files: assume 1
    return value + EXPLORE / math.sqrt(n + 1)


def learned_peak(state: dict, wake: int, sleep: int, length: int, explore: bool = True):
    """Window of `length` minutes (whole hours) with the highest total score.
    explore=False gives the best window by estimates alone (pure exploitation)."""
    if not state.get("hour_est"):
        return None
    n = max(1, round(length / 60))
    best, best_sum = None, -1.0
    for s in range(-(-wake // 60), sleep // 60 - n + 1):
        total = sum(hour_score(state, h, explore) for h in range(s, s + n))
        if total > best_sum:
            best, best_sum = s, total
    return None if best is None else (best * 60, (best + n) * 60)


def feedback(state: dict) -> None:
    rows = state.get("last_plan")
    if not rows:
        print("No saved plan to rate. Run the planner first.")
        return
    print("Rate your productivity for each hard task (1-5, Enter to skip):")
    ratings = []
    for row in rows:
        if row["difficulty"] != "hard":
            ratings.append(None)
            continue
        label = f"{fmt(row['start'])}-{fmt(row['start'] + row['duration'])} {row['name']}"
        v = input(f"  {label}: ").strip()
        ratings.append(int(v) if v.isdigit() and 1 <= int(v) <= 5 else None)
    update_estimates(state, rows, ratings)
    state["last_plan"] = []                       # avoid counting the same day twice
    save_state(state)
    w, sl, ln = state.get("wake", hm("07:00")), state.get("sleep", hm("23:00")), state.get("peak_len", 180)
    best, nxt = learned_peak(state, w, sl, ln, explore=False), learned_peak(state, w, sl, ln)
    if best:
        print(f"Best known peak hours: {fmt(best[0])}-{fmt(best[1])}")
    if nxt and nxt != best:
        print(f"Suggestion for next time (exploring): {fmt(nxt[0])}-{fmt(nxt[1])}")
