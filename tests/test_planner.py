"""Unit tests.  Run from the project folder:   python -m unittest -v"""
import copy
import unittest

import planner.learner as L
import planner.llm as llm
from evaluate import random_day
from planner.config import HARD_GAP, MAX_SESSION, hm
from planner.models import Block, Profile, Task
from planner.replan import apply_operations
from planner.scheduler import BUFFER, best_plan, refine
from planner.splitting import split_tasks
from planner.utility import fatigue_excess, utility

P = Profile(hm("07:00"), hm("23:00"), hm("09:00"), hm("12:00"))


class TestPlannerInvariants(unittest.TestCase):
    def assertValid(self, plan, p, blocks=()):
        spans = sorted((s, s + t.duration, t.difficulty == "hard") for t, s in plan)
        for s, e, _ in spans:                                     # inside awake hours
            self.assertGreaterEqual(s, p.wake)
            self.assertLessEqual(e, p.sleep)
        for a, b in zip(spans, spans[1:]):                        # breaks between tasks
            need = HARD_GAP if a[2] and b[2] else BUFFER
            self.assertGreaterEqual(b[0] - a[1], need)
        for blk in blocks:                                        # fixed commitments respected
            for s, e, _ in spans:
                self.assertTrue(e + BUFFER <= blk.start or s >= blk.end + BUFFER)

    def test_random_days_are_valid(self):
        for seed in range(40):
            p, blocks, tasks = random_day(seed)
            work, _ = split_tasks(tasks)
            plan, u = best_plan(work, p, n=100, seed=0, blocks=blocks)
            self.assertValid(plan, p, blocks)
            self.assertTrue(0.0 <= u <= 1.0, f"seed {seed}: U={u}")

    def test_hard_task_goes_to_peak(self):
        plan, u = best_plan([Task("Study", 120, "hard")], P)
        self.assertEqual(plan[0][1], hm("09:00"))
        self.assertAlmostEqual(u, 1.0)

    def test_deadline_respected_when_feasible(self):
        t = Task("A", 120, "hard", hm("10:00"))
        (task, start), = best_plan([t], P)[0]
        self.assertLessEqual(start + task.duration, hm("10:00"))

    def test_fixed_commitment_respected(self):
        blocks = [Block("Lecture", hm("09:00"), hm("10:30"))]
        plan, _ = best_plan([Task("Study", 120, "hard")], P, blocks=blocks)
        self.assertEqual(len(plan), 1)
        self.assertValid(plan, P, blocks)

    def test_hard_tasks_need_longer_gap(self):
        plan, _ = best_plan([Task("A", 120, "hard"), Task("B", 120, "hard")], P)
        a, b = sorted(plan, key=lambda x: x[1])
        self.assertGreaterEqual(b[1] - (a[1] + a[0].duration), HARD_GAP)

    def test_high_priority_kept_when_day_is_full(self):
        p = Profile(hm("08:00"), hm("12:00"), hm("08:00"), hm("12:00"))
        tasks = [Task("reading", 120, "hard", None, None, 1), Task("report", 120, "hard", None, None, 3)]
        plan, _ = best_plan(tasks, p)
        self.assertEqual([t.name for t, _ in plan], ["report"])

    def test_start_times_are_clean(self):
        p = Profile(hm("06:20"), hm("23:30"), hm("08:00"), hm("11:30"))
        plan, _ = best_plan([Task("A", 120, "hard"), Task("B", 60, "light")], p)
        for _, s in plan:
            self.assertEqual(s % 15, 0)                       # 08:00, 08:15, ... never 08:05
            self.assertGreaterEqual(s, hm("06:30"))           # first clean time after waking at 06:20

    def test_local_search_never_lowers_utility(self):
        for seed in range(40):
            p, blocks, tasks = random_day(seed)
            work, _ = split_tasks(tasks)
            _, u0 = best_plan(work, p, n=100, seed=0, blocks=blocks, refine_plan=False)
            plan, u1 = best_plan(work, p, n=100, seed=0, blocks=blocks, refine_plan=True)
            self.assertGreaterEqual(u1, u0 - 1e-9)
            self.assertValid(plan, p, blocks)

    def test_local_search_fixes_a_bad_plan(self):
        study, gym = Task("Study", 120, "hard", hm("18:00")), Task("Gym", 60, "light", None, "evening")
        _, u = refine([(study, hm("19:00")), (gym, hm("08:00"))], [study, gym], P)
        self.assertAlmostEqual(u, 1.0)

    def test_pair_moves_fix_known_days(self):
        for seed, before, after in [(69, 0.817, 0.850), (83, 0.770, 0.835)]:
            p, blocks, tasks = random_day(seed)
            work, _ = split_tasks(tasks)
            u0 = best_plan(work, p, n=500, seed=0, blocks=blocks, refine_plan=False)[1]
            u1 = best_plan(work, p, n=500, seed=0, blocks=blocks, refine_plan=True)[1]
            self.assertAlmostEqual(u0, before, places=3)
            self.assertAlmostEqual(u1, after, places=3)


class TestSplitting(unittest.TestCase):
    def test_long_hard_task_is_split(self):
        parts, notes = split_tasks([Task("thesis", 300, "hard", hm("18:00"), "morning", 3)])
        self.assertEqual(sum(t.duration for t in parts), 300)
        self.assertTrue(all(t.duration <= MAX_SESSION["hard"] for t in parts))
        self.assertEqual([t.name for t in parts], ["thesis (1/3)", "thesis (2/3)", "thesis (3/3)"])
        self.assertTrue(all(t.deadline == hm("18:00") and t.priority == 3 and t.preferred == "morning" for t in parts))
        self.assertEqual(len(notes), 1)

    def test_short_task_is_untouched(self):
        t = Task("gym", 60, "light")
        parts, notes = split_tasks([t])
        self.assertIs(parts[0], t)
        self.assertEqual(notes, [])

    def test_long_light_task_uses_light_limit(self):
        parts, _ = split_tasks([Task("clean", 400, "light")])
        self.assertTrue(all(t.duration <= MAX_SESSION["light"] for t in parts))
        self.assertEqual(sum(t.duration for t in parts), 400)


class TestFatigue(unittest.TestCase):
    def test_examples(self):
        self.assertEqual(fatigue_excess([(0, 240)]), 0)                       # exactly the limit
        self.assertEqual(fatigue_excess([(0, 120), (150, 270)]), 0)           # 240 min, short gap
        self.assertEqual(fatigue_excess([(0, 120), (150, 270), (300, 420)]), 120)   # 360 min streak
        self.assertEqual(fatigue_excess([(0, 120), (180, 300), (330, 450)]), 0)     # 60-min break resets

    def test_utility_drops_with_excess(self):
        tasks = [Task(f"T{i}", 120, "hard") for i in range(3)]
        p = Profile(hm("07:00"), hm("23:00"), hm("08:00"), hm("14:00"))
        chain = list(zip(tasks, [hm("08:00"), hm("10:30"), hm("13:00")]))
        rested = list(zip(tasks, [hm("08:00"), hm("10:30"), hm("13:30")]))
        self.assertLess(utility(chain, tasks, p), utility(rested, tasks, p))


class TestReplan(unittest.TestCase):
    def setUp(self):
        self.tasks = [Task("study graph theory", 120, "hard"), Task("gym", 60, "light")]
        self.blocks = [Block("Lecture", hm("09:00"), hm("10:30"))]

    def test_remove_commitment_is_case_insensitive_and_pure(self):
        t0, b0 = copy.deepcopy(self.tasks), copy.deepcopy(self.blocks)
        tasks, blocks, p, msgs, changed = apply_operations(
            [{"op": "remove_commitment", "name": "lecture"}], self.tasks, self.blocks, P)
        self.assertTrue(changed)
        self.assertEqual(blocks, [])
        self.assertEqual((self.tasks, self.blocks), (t0, b0))        # inputs never mutated

    def test_unknown_operation_is_ignored(self):
        *_, changed = apply_operations([{"op": "launch_rocket"}], self.tasks, self.blocks, P)
        self.assertFalse(changed)

    def test_update_priority_and_deadline(self):
        tasks, *_ , changed = apply_operations(
            [{"op": "update_task", "name": "gym", "priority": "high", "deadline": "19:00"}],
            self.tasks, self.blocks, P)
        self.assertTrue(changed)
        gym = next(t for t in tasks if t.name == "gym")
        self.assertEqual((gym.priority, gym.deadline), (3, hm("19:00")))


class TestLearner(unittest.TestCase):
    def test_update_formula_and_counts(self):
        s = {}
        L.update_estimates(s, [{"start": 540, "duration": 120, "difficulty": "hard"}], [1])
        self.assertAlmostEqual(s["hour_est"]["9"], 2.4)
        self.assertAlmostEqual(s["hour_est"]["10"], 2.4)
        self.assertEqual(s["hour_n"], {"9": 1, "10": 1})

    def test_light_tasks_and_skipped_ratings_are_ignored(self):
        s = {}
        L.update_estimates(s, [{"start": 540, "duration": 60, "difficulty": "light"},
                               {"start": 600, "duration": 60, "difficulty": "hard"}], [5, None])
        self.assertEqual(s.get("hour_est", {}), {})

    def test_exploration_prefers_untried_hours(self):
        s = {"hour_est": {"9": 3.2}, "hour_n": {"9": 5}}
        w, sl = hm("07:00"), hm("23:00")
        self.assertEqual(L.learned_peak(s, w, sl, 60, explore=False)[0] // 60, 9)   # best known
        self.assertNotEqual(L.learned_peak(s, w, sl, 60, explore=True)[0] // 60, 9)  # tries another

    def test_old_state_without_counts_still_works(self):
        s = {"hour_est": {"9": 4.0}}
        self.assertAlmostEqual(L.hour_score(s, 9), 4.0 + 1 / 2 ** 0.5)


class TestExplanationFacts(unittest.TestCase):
    def test_facts_are_exact(self):
        p = Profile(hm("06:20"), hm("23:30"), hm("08:00"), hm("11:30"))
        study = Task("study", 120, "hard", hm("18:00"))
        gym = Task("gym", 60, "light", None, "evening")
        big = Task("big", 900, "light", None, None, 3)
        lecture = Block("Lecture", hm("09:00"), hm("10:30"))
        facts = " | ".join(llm.plan_facts([(study, hm("06:50")), (gym, hm("18:05"))],
                                          [study, gym, big], [lecture], p))
        self.assertIn("50 of its 120 min fall inside peak hours", facts)
        self.assertIn("deadline 18:00 is met", facts)
        self.assertIn("preferred period 'evening' is respected", facts)
        self.assertIn("occupies 90 min of the peak hours", facts)
        self.assertIn("'big' (light, 900 min, high priority) did NOT fit", facts)

    def test_missed_deadline_is_reported(self):
        study = Task("study", 120, "hard", hm("18:00"))
        facts = " ".join(llm.plan_facts([(study, hm("17:00"))], [study], [], P))
        self.assertIn("is MISSED", facts)


class TestLLMParsing(unittest.TestCase):
    def run_parse(self, raw):
        old, llm._call = llm._call, lambda prompt, as_json, timeout=None: raw
        try:
            return llm.parse_day("anything")
        finally:
            llm._call = old

    def test_fenced_json_with_invalid_entries(self):
        raw = '''```json
        {"tasks":[{"name":"Study","duration":120,"difficulty":"HARD","deadline":"18:00","preferred":"evening","priority":"high"},
                  {"name":"Gym","duration":60,"difficulty":"weird","priority":"???"},
                  {"name":"Broken","duration":"abc"}, {"name":"Zero","duration":0}],
         "commitments":[{"name":"Lecture","start":"09:00","end":"10:30"},{"name":"Bad","start":"11:00","end":"10:00"}]}
        ```'''
        tasks, blocks = self.run_parse(raw)
        self.assertEqual([t.name for t in tasks], ["Study", "Gym"])
        self.assertEqual((tasks[0].difficulty, tasks[0].priority, tasks[0].deadline), ("hard", 3, hm("18:00")))
        self.assertEqual((tasks[1].difficulty, tasks[1].priority), ("light", 2))
        self.assertEqual([b.name for b in blocks], ["Lecture"])

    def test_invalid_json_raises(self):
        with self.assertRaises(llm.LLMError):
            self.run_parse("this is not json")


if __name__ == "__main__":
    unittest.main()
