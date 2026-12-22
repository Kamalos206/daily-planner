"""Shared constants and time helpers."""
from __future__ import annotations

def hm(s: str) -> int:
    """'09:30' -> minutes since midnight."""
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def fmt(m: int) -> str:
    """minutes since midnight -> '09:30'."""
    return f"{m // 60:02d}:{m % 60:02d}"


PERIODS = {
    "morning": (hm("06:00"), hm("12:00")),
    "afternoon": (hm("12:00"), hm("18:00")),
    "evening": (hm("18:00"), hm("24:00")),
}

# Weights w1..w5 of the utility function (must sum to 1)
WEIGHTS = {"peak": 0.30, "deadline": 0.25, "coverage": 0.20, "pref": 0.10, "rest": 0.15}


# Task priority (used when the day is full) and longest single work session
PRIORITY = {"low": 1, "normal": 2, "high": 3}
PRIORITY_NAME = {v: k for k, v in PRIORITY.items()}
MAX_SESSION = {"hard": 120, "light": 180}   # minutes

# Fatigue rules (minutes)
HARD_GAP = 30      # minimum break between two hard tasks (other tasks need BUFFER only)
LONG_BREAK = 60    # a break this long resets fatigue
MAX_STREAK = 240   # hard work allowed without a LONG_BREAK before the rest term drops
