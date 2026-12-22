"""Splits long tasks into several shorter sessions before planning."""
from __future__ import annotations

import math
from dataclasses import replace

from .config import MAX_SESSION
from .models import Task


def split_tasks(tasks: list[Task]) -> tuple[list[Task], list[str]]:
    """Tasks longer than MAX_SESSION become equal-ish sessions named 'name (i/n)'.
    Each session keeps the task's difficulty, deadline, preference and priority."""
    parts: list[Task] = []
    notes: list[str] = []
    for t in tasks:
        limit = MAX_SESSION.get(t.difficulty, 180)
        if t.duration <= limit:
            parts.append(t)
            continue
        n = math.ceil(t.duration / limit)
        size = math.ceil(t.duration / n / 5) * 5          # round up to 5 minutes
        left = t.duration
        for i in range(1, n + 1):
            d = min(size, left) if i < n else left
            left -= d
            parts.append(replace(t, name=f"{t.name} ({i}/{n})", duration=d))
        notes.append(f"'{t.name}' ({t.duration} min) was split into {n} sessions.")
    return parts, notes
