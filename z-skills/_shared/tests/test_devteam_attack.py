import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), "z-dev-team", "scripts"))
import devteam  # noqa: E402


class ClassifyTests(unittest.TestCase):
    def test_table(self):
        self.assertEqual(devteam.classify_attack(1, 0, False, True), "PIN")
        self.assertEqual(devteam.classify_attack(0, 1, False, True), "BLOCKER")
        self.assertEqual(devteam.classify_attack(1, 1, True, True), "BLOCKER")
        self.assertEqual(devteam.classify_attack(1, 1, False, True), "DISCARD")
        self.assertEqual(devteam.classify_attack(0, 0, True, True), "DISCARD")
        self.assertEqual(devteam.classify_attack(None, None, False, False, body_empty=True), "DISCARD")
        self.assertEqual(devteam.classify_attack(None, None, False, False, body_empty=False), "BLOCKER")


class ParentProbeTests(unittest.TestCase):
    def test_a_failing_parent_run_skips_the_reviewer(self):
        self.assertTrue(devteam.parent_sees_change(1))

    def test_a_passing_parent_run_still_needs_the_reviewer(self):
        self.assertFalse(devteam.parent_sees_change(0))
        self.assertFalse(devteam.parent_sees_change(None))

    def test_criterion_literals_keep_quotes_and_numbers(self):
        self.assertEqual(devteam.criterion_literals(['keep "retry-limit" 30']),
                         ["retry-limit", "30"])


class ModeTests(unittest.TestCase):
    def _slice(self, status="pending", risk="low", size="small"):
        return {"id": "S1", "kind": "code", "status": status, "risk": risk, "size": size,
                "from_review": False, "attempt": 1}

    def test_balanced_pending_is_red_and_red_done_is_green(self):
        os.environ.pop("DEVTEAM_SPLIT", None)
        st = {"fast": 0}
        self.assertEqual(devteam.code_mode(st, self._slice("pending")), "red")
        self.assertEqual(devteam.code_mode(st, self._slice("red-done")), "green")

    def test_turbo_stays_slice(self):
        os.environ.pop("DEVTEAM_SPLIT", None)
        self.assertEqual(devteam.code_mode({"fast": 2}, self._slice()), "slice")

    def test_first_green_stays_lite_and_a_retry_goes_strong(self):
        # Mirrors do_dispatch: RED leaves attempt at 1, the GREEN dispatch
        # increments, then routes. A retry increments once more.
        s = self._slice("red-done")
        s["title"] = "easy"
        s["attempt"] = s["attempt"] + 1
        mode = devteam.code_mode({"fast": 0}, s)
        self.assertEqual(mode, "green")
        self.assertIn("z-programmer-lite", devteam.dispatch_route({}, s, mode))
        s["attempt"] += 1
        self.assertIn("z-programmer-strong", devteam.dispatch_route({}, s, mode))
        red = self._slice("pending")
        red["title"] = "easy"
        self.assertIn("z-programmer-strong", devteam.dispatch_route({}, red, "red"))

    def test_attack_is_due_once_per_report_and_tip(self):
        s = {"status": "green-proved", "attack_report_sha": "abc", "attack_at": "tip1"}
        self.assertFalse(devteam.attack_judgment_due(s, "abc", "tip1"))
        self.assertTrue(devteam.attack_judgment_due(s, "abc", "tip2"))
        self.assertTrue(devteam.attack_judgment_due(s, "def", "tip1"))
        s["attack_closed"] = True
        self.assertFalse(devteam.attack_judgment_due(s, "def", "tip2"))

    def test_prose_attack_report_blocks_instead_of_merging(self):
        import tempfile
        from pathlib import Path
        root = Path(tempfile.mkdtemp())
        reviews = root / ".claude" / "dev-team" / "reviews"
        reviews.mkdir(parents=True)
        (reviews / "attack-S1.md").write_text("APPROVED\nThe slice looks done.\n", encoding="utf-8")
        s = {"status": "inflight", "attack_n": 0}
        st = {"slices": {"S1": s}}
        line = devteam.hold_for_attack(root, st, s, "S1", "tip1")
        self.assertIn("ATTACK BLOCKER S1", line)
        self.assertNotIn("MERGED", line)
        self.assertEqual(s["status"], "green-proved")
        self.assertEqual(s["attack_at"], "tip1")
        self.assertFalse(devteam.attack_judgment_due(
            s, s["attack_report_sha"], "tip1"))

    def test_quick_flag_is_one_lane_and_a_plain_slice_stays_red(self):
        os.environ.pop("DEVTEAM_SPLIT", None)
        quick = self._slice("pending")
        quick["quick"] = True
        self.assertEqual(devteam.code_mode({"fast": 0}, quick), "slice")
        self.assertEqual(devteam.code_mode({"fast": 0}, self._slice("pending")), "red")

    def test_apply_quick_only_when_every_code_slice_is_small(self):
        small = {"kind": "code", "files": ["a.py", "tests/test_a.py"],
                 "risk": "low", "size": "small"}
        wide = {"kind": "code", "files": ["a.py", "b.py", "tests/test_a.py"],
                "risk": "low", "size": "small"}
        one = {"S1": dict(small)}
        self.assertTrue(devteam.apply_quick(one, "short"))
        self.assertTrue(one["S1"]["quick"])
        mixed = {"S1": dict(small), "S2": dict(wide)}
        self.assertFalse(devteam.apply_quick(mixed, "short"))
        self.assertFalse(mixed["S1"].get("quick"))
        risky = {"S1": dict(small, risk="high")}
        self.assertFalse(devteam.apply_quick(risky, "short"))
        self.assertFalse(devteam.apply_quick({"S1": dict(small)}, "full"))
        two = {"S1": dict(small), "S2": dict(small)}
        self.assertFalse(devteam.apply_quick(two, "short"))
        self.assertFalse(two["S1"].get("quick"))

    def test_fast_lane_is_one_lite_pass_and_high_risk_stays_split(self):
        os.environ.pop("DEVTEAM_SPLIT", None)
        low = {"kind": "code", "files": ["a.py", "b.py", "c.py"],
               "risk": "low", "size": "large", "status": "pending",
               "from_review": False, "attempt": 1, "title": "wide"}
        high = {"kind": "code", "files": ["p.py"], "risk": "high", "size": "small",
                "status": "pending", "from_review": False, "attempt": 1, "title": "pay"}
        slices = {"L": dict(low), "H": dict(high)}
        self.assertTrue(devteam.apply_fast_lane(slices, "fast"))
        self.assertTrue(slices["L"]["fast_lane"])
        self.assertTrue(slices["H"].get("fast_lane"))
        self.assertEqual(devteam.code_mode({"fast": 0}, slices["L"]), "slice")
        self.assertEqual(devteam.code_mode({"fast": 0}, slices["H"]), "slice")
        self.assertIn("z-programmer-lite", devteam.dispatch_route({}, slices["L"], "slice"))
        self.assertIn("z-programmer-lite", devteam.dispatch_route({}, slices["H"], "slice"))
        slices["L"]["attempt"] = 2
        self.assertIn("z-programmer-lite", devteam.dispatch_route({}, slices["L"], "slice"))

    def test_a_claimed_lane_sleeps_the_stall_not_another_poll(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        claim = devteam.claim_file(Path(root), "S1")
        claim.parent.mkdir(parents=True)
        claim.write_text(json.dumps({"branch": "b"}))
        st = {"slices": {"S1": {"status": "inflight", "mode": "slice", "id": "S1",
                                "dispatched": 1000}}}
        self.assertEqual(devteam.watch_seconds(Path(root), st, 1000, 20), 20 * 60)
        self.assertEqual(devteam.watch_seconds(Path(root), st, 1000 + 120, 20), 20 * 60 - 120)
        bare = {"slices": {"S1": {"status": "inflight", "mode": "slice", "id": "S2",
                                  "dispatched": 1000}}}
        self.assertEqual(devteam.watch_seconds(Path(root), bare, 1000 + 120, 20), 120)

    def test_split_off_keeps_one_lane(self):
        os.environ["DEVTEAM_SPLIT"] = "off"
        try:
            self.assertEqual(devteam.code_mode({"fast": 0}, self._slice()), "slice")
        finally:
            os.environ.pop("DEVTEAM_SPLIT", None)
