"""Adaptive proof timeout: DEVTEAM_PROOF_TIMEOUT pins it, the plan's top-level proof_timeout seeds
the run's stored value, and every timed-out engine proof doubles it once (cap 7200). Real init in a
temp git repo; the timeout arithmetic is checked on plain state dicts."""
import argparse
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(HERE)), "z-dev-team", "scripts")
sys.path.insert(0, SCRIPTS)

import devteam  # noqa: E402


def init_args(plan):
    return argparse.Namespace(plan=plan, force=False, allow_worktree=True,
                              profile=None, tier=None, fast=None, spike=False)


def timed_out_proofs(n=600):
    """One slice's proof result whose tests and mutant gate both hit the timeout."""
    return {"ran": [], "skipped": [f"tests: timed out after {n}s"], "fail": None,
            "mutant": {"verdict": "skip",
                       "reason": f"test command could not run: timed out after {n}s"}}


class ProofTimeoutTests(unittest.TestCase):
    def test_default_and_state_default(self):
        self.assertEqual(devteam.PROOF_TIMEOUT_DEFAULT, 600)
        with mock.patch.dict(os.environ, {"DEVTEAM_PROOF_TIMEOUT": ""}):
            self.assertEqual(devteam.proof_timeout(), 600)
        st = {}
        self.assertEqual(devteam.proof_timeout(st), 600)   # setdefault seeds the run's value
        self.assertEqual(st["proof_timeout_s"], 600)

    def test_env_override_wins_and_touches_nothing(self):
        st = {}
        with mock.patch.dict(os.environ, {"DEVTEAM_PROOF_TIMEOUT": "90"}):
            self.assertEqual(devteam.proof_timeout(), 90)
            self.assertEqual(devteam.proof_timeout(st), 90)
        self.assertEqual(st, {})                           # the pinned value is not stored

    def test_init_with_plan_field(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        repo = os.path.join(tmp, "repo")
        os.makedirs(repo)
        for args in (["init", "-q"],
                     ["-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
                      "commit", "-q", "--allow-empty", "-m", "init"]):
            subprocess.run(["git"] + args, cwd=repo, check=True, capture_output=True)
        old = os.getcwd()
        self.addCleanup(os.chdir, old)
        os.chdir(repo)
        env = mock.patch.dict(os.environ, {"DEVTEAM_HARNESS": "other",
                                           "DEVTEAM_PROOF_TIMEOUT": ""})
        env.start()
        self.addCleanup(env.stop)
        for pt, want in ((1500, 1500), (60, 60), (7200, 7200),
                         (59, None), (7201, None), ("1200", None), (True, None)):
            plan = {"request": "proof timeout", "proof_timeout": pt,
                    "commands": {"test": "python3 -m pytest -q"},
                    "slices": [{"id": "T01", "title": "one", "kind": "code", "deps": [],
                                "files": ["src/a.py", "tests/test_a.py"],
                                "criteria": ["adds returns 2 for inputs 1 and 1"]}]}
            path = os.path.join(tmp, "plan.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(plan, fh)
            subprocess.run(["git", "reset", "-q", "--hard"], cwd=repo, capture_output=True)
            shutil.rmtree(os.path.join(repo, ".claude"), ignore_errors=True)
            (devteam.common_dir(repo) / devteam.POINTER_FILE).unlink(missing_ok=True)
            with contextlib.redirect_stdout(io.StringIO()):
                devteam.cmd_init(init_args(path))
            st = devteam.load_state(devteam.find_root())
            if want is None:
                self.assertNotIn("proof_timeout_s", st, pt)
                self.assertEqual(devteam.proof_timeout(st), 600, pt)
            else:
                self.assertEqual(st["proof_timeout_s"], want, pt)
                self.assertEqual(devteam.proof_timeout(st), want, pt)

    def test_timed_out_proof_doubles_once_and_prints_one_note(self):
        st = {"proof_timeout_s": 600}
        with mock.patch.dict(os.environ, {"DEVTEAM_PROOF_TIMEOUT": ""}):
            note = devteam._proof_timeout_note(st, {"S1": timed_out_proofs()})
        self.assertEqual(st["proof_timeout_s"], 1200)
        self.assertTrue(note.startswith("NOTE: proof timed out after 600s"), note)
        self.assertIn("this run's proof timeout is now 1200s", note)
        self.assertIn("next S1 run in the background", note)
        # a proof already at the stored value from an earlier wake doubles again: it timed out at 1200
        with mock.patch.dict(os.environ, {"DEVTEAM_PROOF_TIMEOUT": ""}):
            with contextlib.redirect_stdout(io.StringIO()):
                devteam._proof_timeout_note(st, {"S1": timed_out_proofs(1200)})
        self.assertEqual(st["proof_timeout_s"], 2400)

    def test_proof_all_prints_the_note_once_per_change(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(root), True)
        st = {"slices": {"S1": {"status": "inflight", "mode": "slice", "id": "S1"},
                         "S2": {"status": "inflight", "mode": "slice", "id": "S2"}},
              "gate": "file", "commands": {}}
        proofs = timed_out_proofs()
        with mock.patch.object(devteam, "proof_one", return_value=proofs), \
                mock.patch.dict(os.environ, {"DEVTEAM_PROOF_TIMEOUT": "", "DEVTEAM_PROOF": ""}):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                got = devteam.proof_all(root, st, ["S1", "S2"], [{}, {}])
        self.assertEqual(st["proof_timeout_s"], 1200)      # two timed-out proofs, ONE doubling
        self.assertEqual(buf.getvalue().count("NOTE: proof timed out after 600s"), 1)
        self.assertIn("proof timeout is now 1200s", buf.getvalue())
        self.assertEqual(got["S1"], proofs)

    def test_a_run_without_the_stored_value_adapts_from_the_default(self):
        st = {}                                            # a run init'ed before the field existed
        with mock.patch.dict(os.environ, {"DEVTEAM_PROOF_TIMEOUT": ""}):
            with contextlib.redirect_stdout(io.StringIO()):
                devteam._proof_timeout_note(st, {"S1": timed_out_proofs()})
        self.assertEqual(st["proof_timeout_s"], 1200)

    def test_cap_at_7200_and_silence_once_capped(self):
        st = {"proof_timeout_s": 5000}
        with mock.patch.dict(os.environ, {"DEVTEAM_PROOF_TIMEOUT": ""}):
            note = devteam._proof_timeout_note(st, {"S1": timed_out_proofs(5000)})
        self.assertEqual(st["proof_timeout_s"], 7200)
        self.assertIn("proof timeout is now 7200s", note)
        with mock.patch.dict(os.environ, {"DEVTEAM_PROOF_TIMEOUT": ""}):
            note = devteam._proof_timeout_note(st, {"S1": timed_out_proofs(7200)})
        self.assertIsNone(note)                            # capped: no change, no second NOTE
        self.assertEqual(st["proof_timeout_s"], 7200)

    def test_pinned_env_never_adapts(self):
        st = {"proof_timeout_s": 600}
        with mock.patch.dict(os.environ, {"DEVTEAM_PROOF_TIMEOUT": "60"}):
            note = devteam._proof_timeout_note(st, {"S1": timed_out_proofs(60)})
        self.assertIsNone(note)
        self.assertEqual(st["proof_timeout_s"], 600)

    def test_doubling_follows_the_stored_value_not_the_reported_seconds(self):
        st = {"proof_timeout_s": 1800}
        with mock.patch.dict(os.environ, {"DEVTEAM_PROOF_TIMEOUT": ""}):
            note = devteam._proof_timeout_note(st, {"S1": timed_out_proofs(600)})
        self.assertEqual(st["proof_timeout_s"], 3600)      # "double the stored value", literally
        self.assertIn("after 600s", note)


if __name__ == "__main__":
    unittest.main()
