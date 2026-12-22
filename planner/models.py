"""Data models: Task, Profile, Plan."""
from __future__ import annotations

from dataclasses import dataclass

@dataclass
class Task:
    name: str
    duration: int                  # minutes
    difficulty: str                # "hard" or "light"
    deadline: int | None = None    # minutes since midnight
    preferred: str | None = None   # "morning" / "afternoon" / "evening"
    priority: int = 2              # 1 = low, 2 = normal, 3 = high


@dataclass
class Profile:
    wake: int
    sleep: int
    peak_start: int
    peak_end: int


@dataclass
class Block:
    """A fixed commitment (class, appointment) the planner must work around."""
    name: str
    start: int   # minutes since midnight
    end: int


Plan = list  # list of (Task, start_minute)
