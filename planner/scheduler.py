"""Planner: greedy slot placement + search over task orders."""
from __future__ import annotations

import random
from itertools import permutations

from .config import HARD_GAP, PERIODS, WEIGHTS
from .models import Block, Plan, Profile, Task
from .utility import fatigue_excess, utility


GRID = 15      # candidate start times every 15 minutes
BUFFER = 10    # minimum break between two tasks


def grid_starts(p: Profile, duration: int) -> range:
    """Allowed start times: every GRID minutes on the clock (08:00, 08:15, ...), inside the awake hours."""
    first = -(-p.wake // GRID) * GRID               # next multiple of GRID at or after wake
    return range(first, p.sleep - duration + 1, GRID)


def slot_score(t: Task, s: int, p: Profile, hard_iv: list[tuple[int, int]] | None = None) -> float:
    """Local score of starting task t at minute s (same terms as U).
    hard_iv = intervals of hard tasks already placed (for the fatigue penalty)."""
    e = s + t.duration
    overlap = max(0, min(e, p.peak_end) - max(s, p.peak_start))
    sc = 0.0
    if t.difficulty == "hard":
        sc += WEIGHTS["peak"] * overlap / t.duration
        before = hard_iv or []
        extra = fatigue_excess(before + [(s, e)]) - fatigue_excess(before)
        sc -= WEIGHTS["rest"] * min(1.0, extra / t.duration)     # fatigue penalty
    else:
        sc -= 0.05 * overlap / t.duration          # keep peak hours free for hard tasks
    if t.deadline is not None and e <= t.deadline:
        sc += WEIGHTS["deadline"]
    if t.preferred in PERIODS:
        lo, hi = PERIODS[t.preferred]
        if lo <= s < hi:
            sc += WEIGHTS["pref"]
    return sc


def place_greedy(order: list[Task], p: Profile, blocks: list[Block] | None = None) -> Plan:
    """Place tasks one by one, each at its best free slot.
    Two hard tasks need HARD_GAP minutes between them, anything else BUFFER."""
    busy = [(b.start, b.end, False) for b in blocks or []]   # fixed commitments are already busy
    plan: Plan = []
    hard_iv: list[tuple[int, int]] = []
    for t in order:
        is_hard = t.difficulty == "hard"
        best_s, best_sc = None, -1e9
        for s in grid_starts(p, t.duration):
            e = s + t.duration
            if any(s < be + (HARD_GAP if is_hard and bh else BUFFER)
                   and bs < e + (HARD_GAP if is_hard and bh else BUFFER)
                   for bs, be, bh in busy):
                continue                              # too close to another task
            sc = slot_score(t, s, p, hard_iv)
            if sc > best_sc:                          # ties -> earliest slot
                best_s, best_sc = s, sc
        if best_s is not None:
            plan.append((t, best_s))
            busy.append((best_s, best_s + t.duration, is_hard))
            if is_hard:
                hard_iv.append((best_s, best_s + t.duration))
    return plan


def _fits(t: Task, s: int, busy: list) -> bool:
    """Can task t start at s without breaking the break rules against the busy intervals?"""
    e, hard = s + t.duration, t.difficulty == "hard"
    return not any(s < be + (HARD_GAP if hard and bh else BUFFER)
                   and bs < e + (HARD_GAP if hard and bh else BUFFER)
                   for bs, be, bh in busy)


PAIR_K = 12     # in pair moves, only the K best-looking slots of each task are tried


def _best_slots(t: Task, busy: list, hard_iv: list, p: Profile, k: int) -> list[int]:
    """The k most promising free start times for task t (by slot_score; ties -> earliest)."""
    slots = [s for s in grid_starts(p, t.duration) if _fits(t, s, busy)]
    slots.sort(key=lambda s: (-slot_score(t, s, p, hard_iv), s))
    return slots[:k]


def refine(plan: Plan, tasks: list[Task], p: Profile, blocks: list[Block] | None = None,
           max_passes: int = 10):
    """Local search (hill climbing). Two kinds of moves, both scored with the real utility:
    1) move or insert ONE task;  2) re-place TWO tasks together (needed when one task
    must make room for another). A change is kept only if U rises, so U never goes down."""
    fixed = [(b.start, b.end, False) for b in blocks or []]
    plan = list(plan)
    best_u = utility(plan, tasks, p)
    for _ in range(max_passes):
        improved = False

        for t in tasks:                                           # 1) single moves
            current = next((s for x, s in plan if x is t), None)
            busy = fixed + [(s, s + x.duration, x.difficulty == "hard") for x, s in plan if x is not t]
            for s in grid_starts(p, t.duration):
                if s == current or not _fits(t, s, busy):
                    continue
                trial = [(x, y) for x, y in plan if x is not t] + [(t, s)]
                u = utility(trial, tasks, p)
                if u > best_u + 1e-9:
                    plan, best_u, current, improved = trial, u, s, True

        for i, a in enumerate(tasks):                             # 2) pair moves
            for b in tasks[i + 1:]:
                rest = [(x, s) for x, s in plan if x is not a and x is not b]
                busy = fixed + [(s, s + x.duration, x.difficulty == "hard") for x, s in rest]
                hard_iv = [(s, s + x.duration) for x, s in rest if x.difficulty == "hard"]
                for sa in _best_slots(a, busy, hard_iv, p, PAIR_K):
                    busy_a = busy + [(sa, sa + a.duration, a.difficulty == "hard")]
                    hard_a = hard_iv + ([(sa, sa + a.duration)] if a.difficulty == "hard" else [])
                    for sb in _best_slots(b, busy_a, hard_a, p, PAIR_K):
                        trial = rest + [(a, sa), (b, sb)]
                        u = utility(trial, tasks, p)
                        if u > best_u + 1e-9:
                            plan, best_u, improved = trial, u, True
        if not improved:
            break
    return sorted(plan, key=lambda x: x[1]), best_u


def candidate_orders(tasks: list[Task], n: int, rng: random.Random):
    """Priority order first, then every permutation (<=6 tasks) or random shuffles."""
    yield sorted(tasks, key=lambda t: (-t.priority, t.difficulty != "hard",
                                       t.deadline if t.deadline is not None else 1440))
    if len(tasks) <= 6:
        yield from permutations(tasks)
    else:
        for _ in range(n):
            order = tasks[:]
            rng.shuffle(order)
            yield order


def best_plan(tasks: list[Task], p: Profile, n: int = 2000, seed: int | None = None,
              blocks: list[Block] | None = None, refine_plan: bool = True):
    rng = random.Random(seed)
    best, best_u = [], -1.0
    for order in candidate_orders(tasks, n, rng):
        plan = place_greedy(order, p, blocks)
        u = utility(plan, tasks, p)
        if u > best_u:
            best, best_u = plan, u
    if refine_plan and tasks:
        best, best_u = refine(best, tasks, p, blocks)
    return sorted(best, key=lambda x: x[1]), best_u
