"""Tests for the GUI helper functions (no Streamlit needed)."""
import datetime as dt
import unittest

from planner.config import hm
from planner.models import Block, Profile, Task
from planner import viewmodel as vm

P = Profile(hm("07:00"), hm("23:00"), hm("09:00"), hm("12:00"))


class TestTimes(unittest.TestCase):
    def test_conversions(self):
        self.assertEqual(vm.to_minutes(dt.time(9, 30)), 570)
        self.assertEqual(vm.to_minutes("18:00"), 1080)
        self.assertIsNone(vm.to_minutes(None))
        self.assertIsNone(vm.to_minutes(float("nan")))
        self.assertEqual(vm.to_time(570), dt.time(9, 30))
        self.assertEqual(vm.to_time(1440), dt.time(23, 59))        # clamped, never crashes


class TestRows(unittest.TestCase):
    def test_round_trip(self):
        tasks = [Task("Study", 120, "hard", hm("18:00"), "morning", 3), Task("Gym", 60, "light")]
        back, errors = vm.rows_to_tasks(vm.tasks_to_rows(tasks))
        self.assertEqual(errors, [])
        self.assertEqual(back, tasks)

    def test_blank_rows_ignored_and_bad_rows_reported(self):
        rows = [{"Task": None, "Minutes": float("nan"), "Type": None, "Deadline": None, "Prefers": None, "Priority": None},
                {"Task": "  ", "Minutes": 30},
                {"Task": "Read", "Minutes": 0},
                {"Task": "Write", "Minutes": "abc"},
                {"Task": "Ok", "Minutes": 45.0, "Type": "HARD", "Priority": "high"}]
        tasks, errors = vm.rows_to_tasks(rows)
        self.assertEqual([t.name for t in tasks], ["Ok"])
        self.assertEqual((tasks[0].duration, tasks[0].difficulty, tasks[0].priority), (45, "hard", 3))
        self.assertEqual(len(errors), 3)

    def test_missing_type_defaults_to_light(self):
        tasks, errors = vm.rows_to_tasks([{"Task": "Walk", "Minutes": 30}])
        self.assertEqual((tasks[0].difficulty, tasks[0].priority, tasks[0].deadline), ("light", 2, None))

    def test_blocks(self):
        rows = [{"Commitment": "Lecture", "Start": dt.time(9, 0), "End": dt.time(10, 30)},
                {"Commitment": "Bad", "Start": dt.time(11, 0), "End": dt.time(10, 0)},
                {"Commitment": "", "Start": dt.time(11, 0), "End": dt.time(12, 0)},
                {"Commitment": None, "Start": None, "End": None}]
        blocks, errors = vm.rows_to_blocks(rows)
        self.assertEqual(blocks, [Block("Lecture", hm("09:00"), hm("10:30"))])
        self.assertEqual(len(errors), 2)


class TestPlanDay(unittest.TestCase):
    def test_lecture_scenario(self):
        tasks = [Task("Study", 120, "hard", hm("18:00")), Task("Gym", 60, "light", None, "evening")]
        res = vm.plan_day(tasks, [Block("Lecture", hm("09:00"), hm("10:30"))], P)
        times = {r["Item"]: r["Time"] for r in res["rows"]}
        self.assertEqual(times, {"Lecture": "09:00-10:30", "Study": "10:45-12:45", "Gym": "18:00-19:00"})
        self.assertEqual((res["hard_minutes"], res["peak_minutes"]), (120, 75))
        self.assertEqual(res["left"], [])

    def test_split_notes_and_unique_labels(self):
        res = vm.plan_day([Task("Study", 300, "hard"), Task("Study", 300, "hard")], [], P)
        labels = [r["Item"] for r in res["rows"]]
        self.assertEqual(len(labels), len(set(labels)))               # no two bars share a label
        self.assertEqual(len(res["notes"]), 2)

    def test_state_update_matches_cli_format(self):
        res = vm.plan_day([Task("Study", 120, "hard")], [], P)
        upd = vm.plan_state_update(res)
        self.assertEqual(upd["peak_len"], 180)
        self.assertEqual(upd["last_plan"], [{"name": "Study", "start": hm("09:00"), "duration": 120, "difficulty": "hard"}])


class TestAgenda(unittest.TestCase):
    def test_rows_and_labels(self):
        rows = [{"Time": "09:00-10:30", "Item": "Lecture", "Type": "fixed"},
                {"Time": "10:45-12:45", "Item": "Study", "Type": "hard"}]
        out = vm.agenda_html(rows)
        self.assertEqual(out.count('class="agenda-row"'), 2)
        for text in ("09:00-10:30", "Lecture", "Fixed", "Study", "Hard", vm.TYPE_COLORS["hard"]):
            self.assertIn(text, out)

    def test_user_text_is_escaped(self):
        out = vm.agenda_html([{"Time": "09:00-10:00", "Item": "<script>alert(1)</script>", "Type": "light"}])
        self.assertNotIn("<script>", out)
        self.assertIn("&lt;script&gt;", out)

    def test_unknown_type_falls_back_to_light(self):
        self.assertIn("Light", vm.agenda_html([{"Time": "1", "Item": "x", "Type": "weird"}]))

    def test_empty_plan(self):
        self.assertEqual(vm.agenda_html([]), '<div class="agenda"></div>')


if __name__ == "__main__":
    unittest.main()
