"""Utility function U(plan): how good is a candidate plan?"""
from __future__ import annotations

from .config import LONG_BREAK, MAX_STREAK, PERIODS, WEIGHTS
from .models import Plan, Profile, Task


def fatigue_excess(intervals: list[tuple[int, int]]) -> int:
    """Minutes of hard work beyond MAX_STREAK, summed over streaks.
    A streak is a run of hard tasks whose gaps are all shorter than LONG_BREAK."""
    excess, streak, prev_end = 0, 0, None
    for s, e in sorted(intervals):
        if prev_end is not None and s - prev_end >= LONG_BREAK:
            excess += max(0, streak - MAX_STREAK)
            streak = 0
        streak += e - s
        prev_end = e
    return excess + max(0, streak - MAX_STREAK)


def utility(plan: Plan, tasks: list[Task], p: Profile) -> float:
    """U(plan) = w1*peak_fit + w2*deadline_met + w3*coverage + w4*pref_match + w5*rest"""
    scheduled = {id(t): s for t, s in plan}

    # 1) peak_fit: priority-weighted share of hard-task minutes inside peak hours
    hard = [t for t in tasks if t.difficulty == "hard"]
    total_hard = sum(t.priority * t.duration for t in hard)
    in_peak = 0
    for t in hard:
        if id(t) in scheduled:
            s = scheduled[id(t)]
            in_peak += t.priority * max(0, min(s + t.duration, p.peak_end) - max(s, p.peak_start))
    peak_fit = in_peak / total_hard if total_hard else 1.0

    # 2) deadline_met: share of deadline tasks finished in time
    with_dl = [t for t in tasks if t.deadline is not None]
    met = sum(1 for t in with_dl
              if id(t) in scheduled and scheduled[id(t)] + t.duration <= t.deadline)
    deadline_met = met / len(with_dl) if with_dl else 1.0

    # 3) coverage: priority-weighted share of task minutes that fit in the day
    total = sum(t.priority * t.duration for t in tasks)
    done = sum(t.priority * t.duration for t, _ in plan)
    coverage = done / total if total else 1.0

    # 4) pref_match: share of tasks starting in their preferred period
    with_pref = [t for t in tasks if t.preferred in PERIODS]
    ok = 0
    for t in with_pref:
        if id(t) in scheduled:
            lo, hi = PERIODS[t.preferred]
            if lo <= scheduled[id(t)] < hi:
                ok += 1
    pref_match = ok / len(with_pref) if with_pref else 1.0

    # 5) rest: 1 - (hard minutes beyond MAX_STREAK without a LONG_BREAK) / hard minutes
    hard_iv = [(s, s + t.duration) for t, s in plan if t.difficulty == "hard"]
    placed_hard = sum(e - s for s, e in hard_iv)
    rest = 1.0 - fatigue_excess(hard_iv) / placed_hard if placed_hard else 1.0

    return (WEIGHTS["peak"] * peak_fit + WEIGHTS["deadline"] * deadline_met
            + WEIGHTS["coverage"] * coverage + WEIGHTS["pref"] * pref_match
            + WEIGHTS["rest"] * rest)
