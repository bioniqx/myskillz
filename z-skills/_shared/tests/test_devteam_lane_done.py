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
import guard  # noqa: E402

PLAN = {
    "request": "lane finish markers",
    "commands": {"test": "python3 -m pytest -q"},
    "slices": [{
        "id": "T01", "title": "one", "kind": "code", "deps": [],
        "files": ["src/a.py", "tests/test_a.py"],
        "criteria": ["adds returns 2 for inputs 1 and 1"],
    }],
}


class LaneFinishMarkers(unittest.TestCase):
    """Item 2: `done` / `blocked` write the same markers the guard Stop gate writes, so `next`
    can see a finished lane on harnesses whose subagent sessions run no hooks."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.repo = os.path.join(self.tmp, "repo")
        os.makedirs(self.repo)
        for args in (["init", "-q"],
                     ["-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
                      "commit", "-q", "--allow-empty", "-m", "init"]):
            subprocess.run(["git"] + args, cwd=self.repo, check=True, capture_output=True)
        self.old = os.getcwd()
        os.chdir(self.repo)
        self.env = mock.patch.dict(os.environ, {"DEVTEAM_HARNESS": "zcode"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.addCleanup(os.chdir, self.old)
        plan = os.path.join(self.tmp, "plan.json")
        with open(plan, "w", encoding="utf-8") as fh:
            json.dump(PLAN, fh)
        with contextlib.redirect_stdout(io.StringIO()):
            devteam.cmd_init(argparse.Namespace(plan=plan, force=False, allow_worktree=True,
                                                profile=None, tier=None, fast=None, spike=False))
        self.root = devteam.find_root()
        # a slice worktree the lane could run in (done/blocked need top != root)
        self.wt = Path(self.repo) / ".claude" / "worktrees" / "lane"
        with contextlib.redirect_stdout(io.StringIO()):
            devteam.sh(["git", "worktree", "add", "-q", str(self.wt), "-b", "lane-branch", "HEAD"],
                       cwd=self.repo)

    def enter_wt(self):
        os.chdir(self.wt)

    def commit_in_wt(self):
        """One commit on the lane branch inside the footprint, so `done` has work to point at."""
        Path(self.wt, "src").mkdir(exist_ok=True)
        Path(self.wt, "src", "a.py").write_text("def adds(a, b):\n    return a + b\n", encoding="utf-8")
        devteam.git(["add", "--", "src/a.py"], self.wt)
        devteam.git(["-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
                     "commit", "-q", "-m", "test(T01) adds"], self.wt)

    def done(self):
        with contextlib.redirect_stdout(io.StringIO()):
            devteam.cmd_done(argparse.Namespace(id="T01", note="all green"))

    def test_done_writes_the_marker_fields(self):
        self.enter_wt()
        self.commit_in_wt()
        self.done()
        m = devteam.read_marker(self.root, "T01", "done")
        self.assertIsNotNone(m)
        self.assertIsInstance(m["t"], float)
        self.assertEqual(m["worktree"], str(Path.cwd().resolve()))
        self.assertEqual(m["branch"], "lane-branch")
        self.assertEqual(m["note"], "all green")

    def test_done_ignores_untracked_files(self):
        self.enter_wt()
        self.commit_in_wt()
        Path(self.wt, "notes.txt").write_text("scratch\n", encoding="utf-8")
        self.done()                                   # .slice/ scratch is untracked too
        self.assertIsNotNone(devteam.read_marker(self.root, "T01", "done"))

    def test_done_is_refused_while_tracked_changes_are_uncommitted(self):
        self.enter_wt()
        self.commit_in_wt()
        Path(self.wt, "src", "a.py").write_text("changed after the commit\n", encoding="utf-8")
        with self.assertRaises(devteam.DevteamError) as cm:
            self.done()
        self.assertIn("uncommitted changes in this worktree", str(cm.exception))
        self.assertIsNone(devteam.read_marker(self.root, "T01", "done"))   # next never sees a false finish

    def test_done_is_refused_with_no_commit_on_the_branch(self):
        self.enter_wt()                               # HEAD is still the base commit
        with self.assertRaises(devteam.DevteamError) as cm:
            self.done()
        self.assertIn("nothing is committed", str(cm.exception))
        self.assertIsNone(devteam.read_marker(self.root, "T01", "done"))

    def test_blocked_needs_no_commit(self):
        self.enter_wt()                               # a blocked lane may have nothing to show
        with contextlib.redirect_stdout(io.StringIO()):
            devteam.cmd_blocked(argparse.Namespace(id="T01", question="which sha is the base?"))
        self.assertEqual(devteam.read_marker(self.root, "T01", "blocked")["note"], "which sha is the base?")

    def test_blocked_writes_the_question_and_clears_done(self):
        self.enter_wt()
        self.commit_in_wt()
        self.done()
        with contextlib.redirect_stdout(io.StringIO()):
            devteam.cmd_blocked(argparse.Namespace(id="T01", question="which sha is the base?"))
        self.assertIsNone(devteam.read_marker(self.root, "T01", "done"))
        m = devteam.read_marker(self.root, "T01", "blocked")
        self.assertEqual(m["note"], "which sha is the base?")
        self.assertEqual(m["branch"], "lane-branch")

    def test_both_refuse_in_the_integration_checkout(self):
        os.chdir(self.repo)     # the integration checkout itself
        for fn, ns in ((devteam.cmd_done, argparse.Namespace(id="T01", note="x")),
                       (devteam.cmd_blocked, argparse.Namespace(id="T01", question="x"))):
            with self.assertRaises(devteam.DevteamError):
                with contextlib.redirect_stdout(io.StringIO()):
                    fn(ns)
        self.assertIsNone(devteam.read_marker(self.root, "T01", "done"))
        self.assertIsNone(devteam.read_marker(self.root, "T01", "blocked"))

    def test_unknown_slice_is_refused(self):
        self.enter_wt()
        with self.assertRaises(devteam.DevteamError):
            with contextlib.redirect_stdout(io.StringIO()):
                devteam.cmd_done(argparse.Namespace(id="T99", note=""))

    def test_claim_prompt_ends_with_the_last_step_sentence(self):
        st = {"script": "/x/devteam.py"}
        prompt = devteam.claim_prompt(st, {"files": ["src/a.py"], "context": ["src/a.py"]}, "T01")
        self.assertTrue(prompt.endswith(
            "LAST STEP: after your final commit run \"python3 /x/devteam.py done T01\" and stop; "
            "if you cannot finish, run \"python3 /x/devteam.py blocked T01 "
            "--question '<one line>'\" instead."), prompt)
        self.assertIn("CONTEXT: src/a.py", prompt)   # the sentence is appended, nothing replaced

    def test_guard_allows_done_and_blocked_for_a_lane(self):
        self.assertLessEqual({"done", "blocked"}, guard.DEVTEAM_LANE_SUBS)
        self.assertEqual(guard.devteam_subcommand("python3 /x/devteam.py done T01"), "done")
        self.assertEqual(guard.devteam_subcommand("python3 /x/devteam.py blocked T01 --question why"),
                         "blocked")
        # a compound command whose only engine call is a lane helper stays allowed:
        # wrapped_engine_subcommand returns the first found, guard_bash denies on NOT being lane-allowed
        self.assertIn(guard.wrapped_engine_subcommand(
            "cd /wt && python3 /x/devteam.py done T01 && pytest -q"), guard.DEVTEAM_LANE_SUBS)
        # a conductor subcommand in a compound command is still denied
        self.assertEqual(guard.wrapped_engine_subcommand(
            "python3 /x/devteam.py done T01; python3 /x/devteam.py integrate T01"), "integrate")


if __name__ == "__main__":
    unittest.main()
