"""Evaluation of the Daily Plan Decider.

Compares three planners on the same test days, then checks the learner.
Run from the project folder:   python evaluate.py [number_of_random_days]
Everything is seeded, so results are reproducible.
"""
from __future__ import annotations

import random
import statistics as st
import sys
import time

from planner import learner
from planner.config import HARD_GAP, PERIODS, hm
from planner.models import Block, Profile, Task
from planner.scheduler import BUFFER, best_plan, grid_starts
from planner.splitting import split_tasks
from planner.utility import fatigue_excess, utility

SEARCH_BUDGET = 500          # plans tried by the random search / orders tried by ours (>6 tasks)


# ------------------------------------------------------------------ test days
def random_day(seed: int):
    rng = random.Random(seed)
    wake = rng.choice([6, 7, 8]) * 60
    sleep = rng.choice([22, 23]) * 60 + rng.choice([0, 30])
    start = rng.choice([8, 9, 10, 13, 14]) * 60
    p = Profile(wake, sleep, start, start + 180)
    blocks, t = [], rng.choice([8, 9, 10]) * 60
    for i in range(rng.randint(0, 3)):
        dur = rng.choice([60, 90, 120])
        if t + dur > 17 * 60:
            break
        blocks.append(Block(f"Class{i + 1}", t, t + dur))
        t += dur + rng.choice([60, 120, 180])
    tasks = []
    for i in range(rng.randint(3, 6)):
        dur = rng.choice([30, 45, 60, 90, 120, 180, 240])
        deadline = rng.choice([13, 15, 18, 20]) * 60 if rng.random() < 0.3 else None
        pref = rng.choice(list(PERIODS)) if rng.random() < 0.25 else None
        tasks.append(Task(f"T{i + 1}", dur, "hard" if rng.random() < 0.5 else "light",
                          deadline, pref, rng.choice([1, 2, 2, 3])))
    return p, blocks, tasks


def named_days():
    P = lambda w, s, a, b: Profile(hm(w), hm(s), hm(a), hm(b))
    return {
        "Light day": (P("07:00", "23:00", "09:00", "12:00"), [],
                      [Task("Study", 90, "hard"), Task("Emails", 30, "light"), Task("Walk", 45, "light")]),
        "Lecture in peak": (P("07:00", "23:00", "09:00", "12:00"), [Block("Lecture", hm("09:00"), hm("10:30"))],
                            [Task("Study", 120, "hard", hm("18:00")), Task("Gym", 60, "light", None, "evening")]),
        "Exam day (8h)": (P("07:00", "23:00", "08:00", "14:00"), [],
                          [Task("Exam prep", 480, "hard", None, None, 3), Task("Gym", 60, "light"), Task("Cook", 45, "light")]),
        "Fragmented day": (P("08:00", "18:00", "08:00", "11:00"),
                           [Block("Class", hm("11:00"), hm("12:00")), Block("Lab", hm("14:00"), hm("15:00"))],
                           [Task("Project", 240, "hard")]),
        "Overloaded": (P("08:00", "12:00", "08:00", "12:00"), [],
                       [Task("Reading", 120, "hard", None, None, 1), Task("Report", 120, "hard", None, None, 3)]),
        "Deadline pressure": (P("07:00", "23:00", "09:00", "12:00"), [],
                              [Task("Essay", 120, "hard", hm("10:00")), Task("Email", 30, "light", hm("09:00")),
                               Task("Reading", 90, "hard")]),
    }


# -------------------------------------------------------------------- planners
def _conflict(s, e, is_hard, busy):
    for bs, be, bh in busy:
        g = HARD_GAP if is_hard and bh else BUFFER
        if s < be + g and bs < e + g:
            return True
    return False


def _slots(t, p, busy):
    hard = t.difficulty == "hard"
    return [s for s in grid_starts(p, t.duration) if not _conflict(s, s + t.duration, hard, busy)]


def first_fit(tasks, p, blocks):
    """Naive baseline: tasks in the given order, each at the earliest free slot."""
    busy, plan = [(b.start, b.end, False) for b in blocks], []
    for t in tasks:
        ok = _slots(t, p, busy)
        if ok:
            plan.append((t, ok[0]))
            busy.append((ok[0], ok[0] + t.duration, t.difficulty == "hard"))
    return plan


def random_search(tasks, p, blocks, n=SEARCH_BUDGET, seed=0):
    """Baseline: n random plans (random order, random feasible slot); keep the best U."""
    rng, best, best_u = random.Random(seed), [], -1.0
    for _ in range(n):
        order = tasks[:]
        rng.shuffle(order)
        busy, plan = [(b.start, b.end, False) for b in blocks], []
        for t in order:
            ok = _slots(t, p, busy)
            if ok:
                s = rng.choice(ok)
                plan.append((t, s))
                busy.append((s, s + t.duration, t.difficulty == "hard"))
        u = utility(plan, tasks, p)
        if u > best_u:
            best, best_u = plan, u
    return best


def ours_greedy(tasks, p, blocks):
    return best_plan(tasks, p, n=SEARCH_BUDGET, seed=0, blocks=blocks, refine_plan=False)[0]


def ours_refined(tasks, p, blocks):
    return best_plan(tasks, p, n=SEARCH_BUDGET, seed=0, blocks=blocks, refine_plan=True)[0]


FINAL = "ours + local search"
METHODS = {"first-fit": first_fit, "random search": random_search,
           "ours: greedy + orders": ours_greedy, FINAL: ours_refined}


def metrics(plan, tasks, p):
    at = {id(t): s for t, s in plan}
    hard = [t for t in tasks if t.difficulty == "hard"]
    hard_min = sum(t.duration for t in hard)
    inside = sum(max(0, min(at[id(t)] + t.duration, p.peak_end) - max(at[id(t)], p.peak_start))
                 for t in hard if id(t) in at)
    dl = [t for t in tasks if t.deadline is not None]
    met = sum(1 for t in dl if id(t) in at and at[id(t)] + t.duration <= t.deadline)
    return {"U": utility(plan, tasks, p),
            "peak": inside / hard_min if hard_min else None,
            "placed": len(plan) / len(tasks),
            "deadline": met / len(dl) if dl else None,
            "excess": fatigue_excess([(s, s + t.duration) for t, s in plan if t.difficulty == "hard"])}


def run_all(day):
    p, blocks, tasks = day
    work, _ = split_tasks(tasks)                    # every method plans the same sessions
    out = {}
    for name, f in METHODS.items():
        t0 = time.perf_counter()
        plan = f(work, p, blocks)
        out[name] = (metrics(plan, work, p), time.perf_counter() - t0)
    return out


# ------------------------------------------------------------------ reporting
def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else float("nan")


def named_report():
    print("### 1. Named test days (utility U, higher is better)\n")
    print("| Test day | " + " | ".join(METHODS) + " |")
    print("|---|" + "---|" * len(METHODS))
    for label, day in named_days().items():
        r = run_all(day)
        print(f"| {label} | " + " | ".join(f"{r[m][0]['U']:.3f}" for m in METHODS) + " |")
    print()


def random_report(n_days):
    results = [run_all(random_day(seed)) for seed in range(n_days)]
    print(f"### 2. {n_days} random test days (seeds 0-{n_days - 1})\n")
    print("| Method | mean U | sd U | tasks placed | deadlines met | hard min in peak | fatigue excess (min) | s/day |")
    print("|---|---|---|---|---|---|---|---|")
    for m in METHODS:
        ms = [r[m][0] for r in results]
        print(f"| {m} | {mean([x['U'] for x in ms]):.3f} | {st.pstdev([x['U'] for x in ms]):.3f} "
              f"| {mean([x['placed'] for x in ms]):.0%} | {mean([x['deadline'] for x in ms]):.0%} "
              f"| {mean([x['peak'] for x in ms]):.0%} | {mean([x['excess'] for x in ms]):.0f} "
              f"| {mean([r[m][1] for r in results]):.2f} |")
    print()
    print("| Comparison | wins | ties | losses | mean gain in U |\n|---|---|---|---|---|")
    for other in ("first-fit", "random search", "ours: greedy + orders"):
        diffs = [r[FINAL][0]["U"] - r[other][0]["U"] for r in results]
        w, t, l = (sum(d > 1e-9 for d in diffs), sum(abs(d) <= 1e-9 for d in diffs), sum(d < -1e-9 for d in diffs))
        print(f"| {FINAL} vs {other} | {w} | {t} | {l} | {mean(diffs):+.3f} |")
    print()


# ------------------------------------------------------------- learner check
TRUE = {7: 2, 8: 2, 9: 2.5, 10: 2.5, 11: 2.5, 12: 3, 13: 3, 14: 4.5, 15: 4.5, 16: 4.5,
        17: 3.5, 18: 3.5, 19: 3, 20: 3, 21: 2, 22: 2}


def simulate_learner(explore, seed, days=40, noise=0.5):
    """Synthetic user whose hidden best window is 14:00-17:00. Returns (avg rating, last window start)."""
    rng, state, start, total = random.Random(seed), {}, 9, 0.0
    old, learner.EXPLORE = learner.EXPLORE, explore
    try:
        for _ in range(days):
            r = sum(TRUE[h] for h in range(start, start + 3)) / 3 + rng.gauss(0, noise)
            r = min(5.0, max(1.0, r))
            total += r
            learner.update_estimates(state, [{"start": start * 60, "duration": 180, "difficulty": "hard"}], [r])
            start = learner.learned_peak(state, hm("07:00"), hm("23:00"), 180)[0] // 60
    finally:
        learner.EXPLORE = old
    return total / days, start


def learner_report(runs=30):
    print(f"### 3. Learner on a synthetic user ({runs} runs x 40 days, rating noise sd 0.5)\n")
    print("True best window is 14:00-17:00 (true rating 4.50).\n")
    print("| EXPLORE | mean rating over 40 days | sd | runs ending within 1 h of 14:00 |\n|---|---|---|---|")
    for c in (0.0, 0.5, 1.0, 2.0):
        res = [simulate_learner(c, seed) for seed in range(runs)]
        avg = [a for a, _ in res]
        hit = sum(abs(s - 14) <= 1 for _, s in res)
        print(f"| {c} | {mean(avg):.2f} | {st.pstdev(avg):.2f} | {hit}/{runs} |")
    print()


if __name__ == "__main__":
    days = int(sys.argv[1]) if len(sys.argv) > 1 else 40
    print("# Evaluation results\n")
    named_report()
    random_report(days)
    learner_report()
