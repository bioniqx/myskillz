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

PLAN = {
    "request": "engine-made worktrees",
    "commands": {"test": "python3 -m pytest -q"},
    "slices": [{
        "id": "T01", "title": "one", "kind": "code", "deps": [],
        "files": ["src/a.py", "tests/test_a.py"],
        "criteria": ["adds returns 2 for inputs 1 and 1"],
    }],
}


def init_args(plan):
    return argparse.Namespace(plan=plan, force=False, allow_worktree=True,
                              profile=None, tier=None, fast=None, spike=False)


class WorktreeAtDispatch(unittest.TestCase):
    """Item 1: under zcode the engine creates the lane worktree + branch at dispatch, so the
    claim prompt can cd into it (the Agent tool has no isolation parameter)."""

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
        self.plan = os.path.join(self.tmp, "plan.json")
        with open(self.plan, "w", encoding="utf-8") as fh:
            json.dump(PLAN, fh)
        with contextlib.redirect_stdout(io.StringIO()):
            devteam.cmd_init(init_args(self.plan))
        self.root = devteam.find_root()

    def dispatch(self, sid="T01"):
        st = devteam.load_state(self.root)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            blocks, skipped = devteam.do_dispatch(self.root, st, [sid])
        return st, st["slices"][sid], blocks, buf.getvalue()

    def test_first_dispatch_creates_worktree_branch_and_cd_prompt(self):
        st, s, blocks, printed = self.dispatch()
        self.assertTrue(blocks)
        self.assertTrue(s["worktree"])
        wt = Path(s["worktree"])
        self.assertTrue(wt.is_dir(), wt)
        self.assertEqual(os.path.realpath(str(wt)),
                         os.path.realpath(str(Path(self.repo) / ".claude" / "worktrees" / "T01")))
        self.assertEqual(devteam.git(["rev-parse", "--abbrev-ref", "HEAD"], wt), "devteam/T01")
        self.assertTrue(devteam.git_ok(["rev-parse", "--verify", "devteam/T01"], self.root))
        self.assertEqual(devteam.git(["rev-parse", "HEAD"], wt), s["base_sha"])
        prompt = devteam.claim_prompt(st, s, "T01")
        self.assertTrue(prompt.startswith(f"cd {s['worktree']} && python3 "), prompt)
        self.assertIn("never edit the integration checkout", prompt)

    def test_green_dispatch_gets_a_fresh_worktree_from_the_red_sha(self):
        st, s, _, _ = self.dispatch()
        wt = Path(s["worktree"])
        (wt / "tests").mkdir(exist_ok=True)
        (wt / "tests" / "test_a.py").write_text("def test_x():\n    assert 1 == 1\n", encoding="utf-8")
        devteam.sh(["git"] + devteam.NO_SIGN + ["add", "-A"], cwd=wt)
        devteam.sh(["git"] + devteam.NO_SIGN + ["commit", "-q", "-m", "test(T01): red"], cwd=wt)
        red = devteam.git(["rev-parse", "HEAD"], wt)
        # RED acceptance (like integrate): status red-done, the RED worktree is removed
        s["status"], s["red_sha"], s["red_branch"] = "red-done", red, s["branch"]
        devteam.remove_worktree(self.root, wt)
        devteam.save_state(self.root, st)
        self.assertFalse(wt.exists())
        st, s, _, _ = self.dispatch()
        self.assertEqual(s["mode"], "green")
        self.assertTrue(Path(s["worktree"]).is_dir())
        self.assertEqual(devteam.git(["rev-parse", "HEAD"], Path(s["worktree"])), red)
        self.assertEqual(s["base_sha"], red)

    def test_retry_then_dispatch_works(self):
        st, s, _, _ = self.dispatch()
        devteam.write_atomic(devteam.claim_file(self.root, "T01"), json.dumps(
            {"id": "T01", "worktree": s["worktree"], "branch": s["branch"],
             "base": s["base_sha"], "claimed": 1, "attempt": s["attempt"]}))
        with contextlib.redirect_stdout(io.StringIO()):
            devteam.cmd_retry(argparse.Namespace(id="T01", note=None, files=None))
        self.assertFalse(Path(s["worktree"]).exists())          # retry removed the old worktree
        self.assertTrue(devteam.git_ok(["rev-parse", "--verify", "attempt/T01-1"], self.root))
        st, s, blocks, _ = self.dispatch()
        self.assertTrue(blocks)
        self.assertTrue(Path(s["worktree"]).is_dir())
        self.assertEqual(devteam.git(["rev-parse", "--abbrev-ref", "HEAD"], Path(s["worktree"])),
                         "devteam/T01")

    def test_a_leftover_worktree_is_removed_before_recreate(self):
        _, s, _, _ = self.dispatch()
        (Path(s["worktree"]) / "leftover.txt").write_text("x", encoding="utf-8")
        st = devteam.load_state(self.root)
        st["slices"]["T01"]["status"] = "pending"   # re-queue: dispatch the same path again
        devteam.save_state(self.root, st)
        st, s, blocks, _ = self.dispatch()
        self.assertTrue(blocks)
        self.assertFalse((Path(s["worktree"]) / "leftover.txt").exists())

    def test_failure_prints_error_and_the_exact_command(self):
        wtdir = Path(self.repo) / ".claude" / "worktrees"
        if wtdir.exists():
            shutil.rmtree(wtdir)
        wtdir.write_text("not a dir", encoding="utf-8")
        st, s, blocks, printed = self.dispatch()
        self.assertIn("WORKTREE ERROR T01:", printed)
        self.assertIn("git worktree add -q", printed)
        self.assertIsNone(s["worktree"])
        self.assertIsNone(s["branch"])
        self.assertTrue(blocks)      # today's behaviour: the lane is dispatched anyway
        self.assertEqual(st["slices"]["T01"]["status"], "inflight")

    def test_exclude_receives_the_worktrees_line_once(self):
        excl = Path(devteam.git(["rev-parse", "--path-format=absolute", "--git-path",
                                 "info/exclude"], self.root))
        lines = [ln for ln in excl.read_text().splitlines() if ln != ".claude/worktrees/"]
        excl.write_text("\n".join(lines) + "\n", encoding="utf-8")   # pretend init never added it
        self.dispatch()
        self.assertIn(".claude/worktrees/", excl.read_text().splitlines())
        st = devteam.load_state(self.root)
        st["slices"]["T01"]["status"] = "pending"
        devteam.save_state(self.root, st)
        self.dispatch()
        self.assertEqual([ln for ln in excl.read_text().splitlines() if ln == ".claude/worktrees/"],
                         [".claude/worktrees/"])                      # appended once, never twice

    def test_non_zcode_keeps_the_old_prompt_and_creates_nothing(self):
        with mock.patch.dict(os.environ, {"DEVTEAM_HARNESS": "other"}):
            st, s, blocks, _ = self.dispatch()
        self.assertIsNone(s["worktree"])
        self.assertIsNone(s["branch"])
        self.assertFalse((Path(self.repo) / ".claude" / "worktrees").exists())
        prompt = devteam.claim_prompt(st, s, "T01")
        self.assertTrue(prompt.startswith("python3 "), prompt)
        self.assertNotIn("cd ", prompt.split("LAST STEP")[0])


if __name__ == "__main__":
    unittest.main()
