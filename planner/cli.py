"""Command-line interface."""
from __future__ import annotations

import sys

from . import llm
from .config import PERIODS, PRIORITY, PRIORITY_NAME, fmt, hm
from .learner import feedback, learned_peak, load_state, save_state
from .models import Block, Profile, Task
from .replan import apply_operations
from .scheduler import best_plan
from .splitting import split_tasks


def ask(prompt: str, default: str) -> str:
    v = input(f"{prompt} [{default}]: ").strip()
    return v or default


def parse_task(line: str) -> Task:
    """'Study graph theory, 120, hard, 18:00, morning, high' (extras optional, any order)."""
    parts = [x.strip() for x in line.split(",")]
    task = Task(parts[0], int(parts[1]), parts[2].lower())
    for extra in parts[3:]:
        if ":" in extra:
            task.deadline = hm(extra)
        elif extra.lower() in PERIODS:
            task.preferred = extra.lower()
        elif extra.lower() in PRIORITY:
            task.priority = PRIORITY[extra.lower()]
    return task


def parse_block(line: str) -> Block:
    """'Lecture, 08:00, 10:00'"""
    name, start, end = [x.strip() for x in line.split(",")]
    b = Block(name, hm(start), hm(end))
    if b.end <= b.start:
        raise ValueError("end must be after start")
    return b


def read_blocks() -> list[Block]:
    print("\nFixed commitments (classes, appointments): name, start HH:MM, end HH:MM")
    print("Empty line to skip.")
    blocks: list[Block] = []
    while True:
        line = input("# ").strip()
        if not line:
            return blocks
        try:
            blocks.append(parse_block(line))
        except (ValueError, IndexError):
            print("  Invalid format or times, try again.")


def read_tasks() -> list[Task]:
    print("\nEnter tasks: name, minutes, hard|light, [deadline HH:MM], [morning|afternoon|evening], [low|high]")
    print("Empty line to finish.")
    tasks: list[Task] = []
    while True:
        line = input("> ").strip()
        if not line:
            return tasks
        try:
            tasks.append(parse_task(line))
        except (ValueError, IndexError):
            print("  Invalid format, try again.")


def describe_day() -> tuple[list[Task], list[Block]]:
    """AI path: plain-language description -> tasks + commitments.
    Returns empty lists when the user wants (or needs) manual entry instead."""
    print("\nDescribe your day in plain language (classes, tasks, deadlines, preferences).")
    print("Press Enter on an empty line to type them manually instead.")
    text = input("> ").strip()
    if not text:
        return [], []
    try:
        tasks, blocks = llm.parse_day(text)
    except llm.LLMError as e:
        print(f"  AI parsing failed: {e}\n  Switching to manual entry.")
        return [], []
    if not tasks:
        print("  No tasks found. Switching to manual entry.")
        return [], []
    print("\nUnderstood:")
    for b in blocks:
        print(f"  fixed  {fmt(b.start)}-{fmt(b.end)}  {b.name}")
    for t in tasks:
        extra = ""
        if t.deadline is not None:
            extra += f", done by {fmt(t.deadline)}"
        if t.preferred:
            extra += f", prefers {t.preferred}"
        if t.priority != 2:
            extra += f", {PRIORITY_NAME[t.priority]} priority"
        print(f"  task   {t.name}, {t.duration} min, {t.difficulty}{extra}")
    if input("Correct? [Y/n]: ").strip().lower() == "n":
        print("  OK, switching to manual entry.")
        return [], []
    return tasks, blocks


def show_plan(tasks: list[Task], blocks: list[Block], p: Profile):
    work, notes = split_tasks(tasks)          # long tasks become several sessions
    plan, u = best_plan(work, p, blocks=blocks)
    print(f"\n--- Plan (utility U = {u:.3f}) ---")
    print(f"{'Time':<13}{'Task':<28}{'Type'}")
    rows = [(s, s + t.duration, t.name, t.difficulty) for t, s in plan]
    rows += [(b.start, b.end, b.name, "fixed") for b in blocks]
    for s, e, name, kind in sorted(rows):
        print(f"{fmt(s)}-{fmt(e):<7}{name:<28}{kind}")
    for n in notes:
        print(f"({n})")
    left = [t.name for t in work if t.name not in {x.name for x, _ in plan}]
    if left:
        print("\nCould not fit:", ", ".join(left))
    if llm.available():
        try:
            print("\nWhy this plan:\n" + llm.explain_plan(plan, work, blocks, p, u))
        except llm.LLMError as e:
            print(f"\n(Explanation unavailable: {e})")
    return plan, u


def request_change(req: str, tasks: list[Task], blocks: list[Block], p: Profile):
    """Free-text change -> LLM proposes operations -> validated -> user confirms.
    Returns (tasks, blocks, profile, changed)."""
    try:
        ops = llm.interpret_change(req, tasks, blocks, p)
    except llm.LLMError as e:
        print(f"  AI could not interpret the change: {e}")
        return tasks, blocks, p, False
    new_tasks, new_blocks, new_p, msgs, changed = apply_operations(ops, tasks, blocks, p)
    if not msgs:
        print("  No changes understood.")
        return tasks, blocks, p, False
    print("Understood:")
    for m in msgs:
        print(f"  - {m}")
    if not changed:
        print("  Nothing valid to apply.")
        return tasks, blocks, p, False
    if input("Apply? [Y/n]: ").strip().lower() == "n":
        print("  Change cancelled.")
        return tasks, blocks, p, False
    return new_tasks, new_blocks, new_p, True


def main() -> None:
    state = load_state()
    if len(sys.argv) > 1 and sys.argv[1] == "feedback":
        feedback(state)
        return

    print("=== Daily Plan Decider ===")
    wake = hm(ask("Wake time", "07:00"))
    sleep = hm(ask("Sleep time", "23:00")) or 24 * 60
    while wake >= sleep:
        print("Wake time must be before sleep time.")
        wake = hm(ask("Wake time", "07:00"))
        sleep = hm(ask("Sleep time", "23:00")) or 24 * 60
    learned = learned_peak(state, wake, sleep, state.get("peak_len", 180))
    if learned:
        d_start, d_end = fmt(learned[0]), fmt(learned[1])
        best = learned_peak(state, wake, sleep, state.get("peak_len", 180), explore=False)
        if best and best != learned:
            print(f"(Suggesting {d_start}-{d_end} to learn more; your best known peak is "
                  f"{fmt(best[0])}-{fmt(best[1])}. You can type your own below.)")
        else:
            print(f"(Peak hours learned from your feedback: {d_start}-{d_end})")
    else:
        d_start, d_end = "09:00", "12:00"
    while True:
        ps = hm(ask("Peak hours start", d_start))
        pe = hm(ask("Peak hours end", d_end)) or 24 * 60
        if ps < pe and ps < sleep and pe > wake:
            break
        print("Peak must start before it ends and overlap your awake hours.")
    p = Profile(wake, sleep, ps, pe)

    tasks: list[Task] = []
    blocks: list[Block] = []
    if llm.available():
        tasks, blocks = describe_day()
    else:
        print("\n(Tip: set GEMINI_API_KEY to describe your day in plain language.)")
    if not tasks:
        blocks = read_blocks()
        tasks = read_tasks()
    if not tasks:
        print("No tasks entered.")
        return

    p0 = p                       # profile as entered; replanning changes apply to today only
    plan, u = show_plan(tasks, blocks, p)
    while llm.available():
        req = input("\nAnything to change? (e.g. 'the lecture is cancelled'; Enter to finish)\n> ").strip()
        if not req:
            break
        tasks, blocks, p, changed = request_change(req, tasks, blocks, p)
        if changed:
            plan, u = show_plan(tasks, blocks, p)

    state.update(
        wake=p0.wake, sleep=p0.sleep, peak_len=p0.peak_end - p0.peak_start,
        last_plan=[{"name": t.name, "start": s, "duration": t.duration,
                    "difficulty": t.difficulty} for t, s in plan])
    save_state(state)
    print("\nAfter your day, run `python main.py feedback` to rate it.")
