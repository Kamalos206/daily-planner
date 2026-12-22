import pytest
from streamlit.testing.v1 import AppTest
from planner.learner import learned_peak
"""Smoke tests for the Streamlit app, using Streamlit's built-in AppTest (skipped if not installed)."""
import datetime as dt
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

try:
    from streamlit.testing.v1 import AppTest
except ImportError:                                   # Streamlit not installed
    AppTest = None

import planner.learner as learner
import planner.llm as llm

CHANGE = json.dumps({"operations": [{"op": "remove_commitment", "name": "lecture"},
                                    {"op": "set_peak", "start": "14:00", "end": "17:00"}]})


def fake_gemini(prompt, as_json, timeout=None):
    """Pretends to be Gemini: a change proposal for change requests, plain text otherwise."""
    return CHANGE if "update a daily plan" in prompt else "(explanation)"


APP = str(Path(__file__).resolve().parent.parent / "app.py")


def button(at, label):
    return next(b for b in at.button if b.label == label)


@unittest.skipIf(AppTest is None, "streamlit is not installed")
class TestApp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        patch_state = mock.patch.object(learner, "STATE_FILE", Path(self.tmp.name) / "state.json")
        patch_state.start()
        self.addCleanup(patch_state.stop)
        self.addCleanup(self.tmp.cleanup)
        env = mock.patch.dict(os.environ, {}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("GEMINI_API_KEY", None)

    def run_app(self):
        return AppTest.from_file(APP, default_timeout=60).run()

    def test_starts_without_errors(self):
        at = self.run_app()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        self.assertEqual([t.value for t in at.title], ["Daily Plan Decider"])

    def test_example_day_can_be_planned(self):
        at = self.run_app()
        button(at, "Load example day").click().run()
        self.assertEqual(len(at.session_state["tasks_rows"]), 4)
        button(at, "Plan my day").click().run()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        self.assertIn("Utility U", [m.label for m in at.metric])
        res = at.session_state["result"]
        self.assertGreater(res["u"], 0.5)
        self.assertEqual(res["left"], [])

    def test_clear_all_empties_the_tables(self):
        at = self.run_app()
        button(at, "Load example day").click().run()
        button(at, "Plan my day").click().run()
        self.assertIsNotNone(at.session_state["result"])
        button(at, "Clear all").click().run()
        self.assertEqual(at.session_state["tasks_rows"], [])
        self.assertIsNone(at.session_state["result"])
        self.assertTrue(button(at, "Plan my day").disabled)          # nothing to plan

    def test_ai_box_fills_the_tables(self):
        canned = json.dumps({"tasks": [{"name": "Study", "duration": 120, "difficulty": "hard",
                                        "deadline": "18:00", "preferred": None, "priority": "high"}],
                             "commitments": [{"name": "Lecture", "start": "09:00", "end": "10:30"}]})
        os.environ["GEMINI_API_KEY"] = "dummy"
        with mock.patch.object(llm, "_call", lambda prompt, as_json, timeout=None: canned):
            at = self.run_app()
            at.text_area[0].set_value("lecture 9 to 10:30, study 2h before 6pm").run()
            button(at, "Understand with AI").click().run()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        self.assertEqual(at.session_state["tasks_rows"][0]["Task"], "Study")
        self.assertEqual(at.session_state["tasks_rows"][0]["Priority"], "high")
        self.assertEqual(at.session_state["blocks_rows"][0]["Commitment"], "Lecture")

    def test_ai_failure_shows_error_not_crash(self):
        os.environ["GEMINI_API_KEY"] = "dummy"
        with mock.patch.object(llm, "_call", mock.Mock(side_effect=llm.LLMError("boom"))):
            at = self.run_app()
            at.text_area[0].set_value("anything").run()
            button(at, "Understand with AI").click().run()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        self.assertTrue(any("boom" in e.value for e in at.error))

    def test_feedback_updates_the_learner(self):
        learner.save_state({"last_plan": [{"name": "Study", "start": 540, "duration": 120, "difficulty": "hard"}],
                            "wake": 420, "sleep": 1380, "peak_len": 180})
        at = self.run_app()
        at.radio[0].set_value(1)
        button(at, "Save ratings").click().run()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        state = learner.load_state()
        self.assertAlmostEqual(state["hour_est"]["9"], 2.4)
        self.assertEqual(state["last_plan"], [])

    def planned_example(self):
        """Run the app with a fake Gemini, load the example day and plan it."""
        os.environ["GEMINI_API_KEY"] = "dummy"
        at = self.run_app()
        button(at, "Load example day").click().run()
        button(at, "Plan my day").click().run()
        return at

    def test_change_request_apply_updates_tables_profile_and_plan(self):
        with mock.patch.object(llm, "_call", fake_gemini):
            at = self.planned_example()
            at.text_input(key="change_text").set_value("the lecture is cancelled, my peak is 14 to 17").run()
            button(at, "Ask AI to change").click().run()
            self.assertFalse(at.exception, [e.value for e in at.exception])
            self.assertEqual(at.session_state["pending_change"]["blocks"], [])       # proposed, not yet applied
            self.assertEqual(len(at.session_state["blocks_rows"]), 1)
            button(at, "Apply change").click().run()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        self.assertEqual(at.session_state["blocks_rows"], [])
        self.assertEqual(at.session_state["peak_start"], dt.time(14, 0))
        res = at.session_state["result"]                                             # re-planned automatically
        self.assertEqual((res["blocks"], res["profile"].peak_start), ([], 14 * 60))
        self.assertIsNone(at.session_state["pending_change"])
        self.assertTrue(any("Applied" in s.value for s in at.success))

    def test_change_request_cancel_changes_nothing(self):
        with mock.patch.object(llm, "_call", fake_gemini):
            at = self.planned_example()
            at.text_input(key="change_text").set_value("the lecture is cancelled").run()
            button(at, "Ask AI to change").click().run()
            self.assertIsNotNone(at.session_state["pending_change"])
            button(at, "Cancel").click().run()
        self.assertIsNone(at.session_state["pending_change"])
        self.assertEqual(len(at.session_state["blocks_rows"]), 1)
        self.assertEqual(at.session_state["peak_start"], dt.time(9, 0))

    def test_change_request_failure_is_reported(self):
        with mock.patch.object(llm, "_call", fake_gemini):
            at = self.planned_example()
        with mock.patch.object(llm, "_call", mock.Mock(side_effect=llm.LLMError("boom"))):
            at.text_input(key="change_text").set_value("anything").run()
            button(at, "Ask AI to change").click().run()
        self.assertFalse(at.exception, [e.value for e in at.exception])
        self.assertTrue(any("boom" in e.value for e in at.error))
        self.assertIsNone(at.session_state["pending_change"])

    def test_change_request_without_key_is_disabled(self):
        at = self.run_app()
        button(at, "Load example day").click().run()
        button(at, "Plan my day").click().run()
        self.assertTrue(button(at, "Ask AI to change").disabled)


if __name__ == "__main__":
    unittest.main()


@pytest.mark.parametrize("start,end,errors,warnings", [
    (4, 6, 1, 0), (6, 9, 0, 1), (9, 12, 0, 0)])
def test_peak_against_awake_hours(start, end, errors, warnings):
    at = AppTest.from_file(str(Path(__file__).parent.parent / "app.py"), default_timeout=60)
    at.session_state["peak_start"] = dt.time(start, 0)
    at.session_state["peak_end"] = dt.time(end, 0)
    at.run()
    assert (len(at.sidebar.error), len(at.sidebar.warning)) == (errors, warnings)


def test_suggested_peak_never_starts_before_wake():
    state = {"hour_est": {"7": 5, "8": 5, "9": 5}}
    assert learned_peak(state, 7 * 60 + 30, 23 * 60, 180)[0] >= 8 * 60


def test_midnight_bedtime_is_accepted():
    at = AppTest.from_file(str(Path(__file__).parent.parent / "app.py"), default_timeout=60)
    at.session_state["sleep"] = dt.time(0, 0)
    at.run()
    assert not at.sidebar.error


def test_facts_say_when_a_task_has_no_deadline():
    from planner.llm import plan_facts
    from planner.models import Profile, Task
    task = Task("Write report", 90, "hard")
    facts = plan_facts([(task, 420)], [task], [], Profile(420, 1380, 540, 720))
    assert "it has no deadline" in facts[0]
