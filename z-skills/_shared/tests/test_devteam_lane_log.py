"""Lane liveness from the lane's own model I/O log (ZCode only): a mid-turn lane is alive, a turn
that ended is idle then stalled, an API error is LANE DOWN, and the turn budget replaces the
maxTurns ZCode never enforced. Real engine over a temp git repo; only the rollout files are faked
through DEVTEAM_ROLLOUT_DIR."""
import argparse
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(HERE)), "z-dev-team", "scripts")
sys.path.insert(0, SCRIPTS)

import devteam  # noqa: E402

PLAN = {
    "request": "lane log liveness",
    "commands": {"test": "python3 -m pytest -q"},
    "slices": [{
        "id": "T01", "title": "one", "kind": "code", "deps": [],
        "files": ["src/a.py", "tests/test_a.py"],
        "criteria": ["adds returns 2 for inputs 1 and 1"],
    }],
}

STALL_MIN = 10                    # DEVTEAM_STALL_MINUTES for every test: the window is 600s
NEVER_OVERDUE = "100000"          # neutralise the turn budget unless a test overrides it


def init_args(plan):
    return argparse.Namespace(plan=plan, force=False, allow_worktree=True,
                              profile=None, tier=None, fast=None, spike=False)


DECOY = ('the request echoes an older record: "response":{"finishReason":"stop"} and '
         '"error":{"message":"old failure"} - none of it is this record\'s own')


def rec(finish="tool-calls", error=None, pad=0, decoy=False):
    """One model I/O record the way ZCode appends it: one compact JSON object per line in
    ZCode's own key order. `error` (when there is one) comes BEFORE `response`, and an error
    record's response carries no finishReason at all. `pad` grows the request as a long context
    does (real records run to several MiB); `decoy` puts key-shaped text inside the request."""
    o = {"completedAt": "2026-12-03T00:00:01Z", "durationMs": 5}
    if error is not None:
        o["error"] = {"message": error, "name": "TerminalStreamChunkError", "stack": "x"}
    o.update({"requestId": "req-1", "attempt": 1, "model": "m",
              "request": {"messages": [{"role": "user", "content": (DECOY + " " if decoy else "") + "x" * pad}]}})
    o["response"] = ({"headers": {}, "toolCalls": [], "usage": {}} if error is not None
                     else {"finishReason": finish, "choices": []})
    o.update({"sessionId": "sess-lane-1", "querySource": "subagent", "startedAt": "2026-12-03T00:00:00Z",
              "traceId": "t", "turnId": "u", "type": "model-io"})
    return json.dumps(o, separators=(",", ":")) + "\n"


class LaneLogBase(unittest.TestCase):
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
        self.rollout = Path(self.tmp) / "rollout"
        self.rollout.mkdir()
        self.env = mock.patch.dict(os.environ, {
            "DEVTEAM_HARNESS": "zcode", "DEVTEAM_ROLLOUT_DIR": str(self.rollout),
            "DEVTEAM_STALL_MINUTES": str(STALL_MIN), "DEVTEAM_LANE_BUDGET_MIN": NEVER_OVERDUE,
            "ZCODE_SESSION_ID": "sess-lane-1", "CLAUDE_CODE_SESSION_ID": "sess-lane-1"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.addCleanup(os.chdir, self.old)
        self.plan = os.path.join(self.tmp, "plan.json")
        with open(self.plan, "w", encoding="utf-8") as fh:
            json.dump(PLAN, fh)
        with contextlib.redirect_stdout(io.StringIO()):
            devteam.cmd_init(init_args(self.plan))
        self.root = devteam.find_root()

    def inflight(self, sid="T01", agent="z-programmer-strong", ago_min=0, session="sess-lane-1"):
        """A dispatched lane (re-queued first when already in flight), dispatched `ago_min` ago."""
        st = devteam.load_state(self.root)
        s = st["slices"][sid]
        if s["status"] == "inflight":
            s["status"] = "pending"
        with contextlib.redirect_stdout(io.StringIO()):
            devteam.do_dispatch(self.root, st, [sid])
        s = st["slices"][sid]
        s["dispatched"] = int(time.time()) - int(ago_min) * 60
        s["history"] = []
        s["route"] = f"Agent(subagent_type={agent}, description='one')"
        if session:
            s["lane_session"] = session
        devteam.save_state(self.root, st)
        return s

    def write_log(self, lines, ago_s, session="sess-lane-1"):
        """Fabricate the lane's rollout log and backdate its mtime."""
        path = self.rollout / ("model-io-" + session + ".jsonl")
        path.write_text("".join(lines), encoding="utf-8")
        os.utime(path, (time.time() - ago_s, time.time() - ago_s))
        return path


class LaneLogTests(LaneLogBase):
    def test_mid_turn_fresh_log_is_never_stalled_even_past_the_window(self):
        self.inflight(ago_min=STALL_MIN * 4)            # long past the stall window
        self.write_log([rec()], ago_s=30)               # the lane wrote a record seconds ago
        st = devteam.load_state(self.root)
        self.assertEqual(devteam.stalled_lanes(self.root, st, now_ts=int(time.time())), [])
        self.assertEqual(devteam.stall_lines(self.root, st, now_ts=int(time.time())), [])

    def test_mid_turn_log_idle_three_windows_is_a_stalled_safety_net(self):
        self.inflight(ago_min=STALL_MIN * 20)
        self.write_log([rec()], ago_s=STALL_MIN * 2 * 60)        # two windows idle: still alive
        st = devteam.load_state(self.root)
        self.assertEqual(devteam.stalled_lanes(self.root, st, now_ts=int(time.time())), [])
        self.write_log([rec()], ago_s=STALL_MIN * 3 * 60 + 90)   # past three windows
        st = devteam.load_state(self.root)
        self.assertEqual(devteam.stalled_lanes(self.root, st, now_ts=int(time.time())), [("T01", 31)])
        lines = devteam.stall_lines(self.root, st, now_ts=int(time.time()))
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("STALLED? T01: no model activity for 31 min mid-turn", lines[0])

    def test_last_record_error_prints_lane_down_and_is_not_stalled(self):
        self.inflight(ago_min=STALL_MIN * 4)
        self.write_log([rec(), rec(error='api said "boom" now')], ago_s=120)
        st = devteam.load_state(self.root)
        self.assertEqual(devteam.stalled_lanes(self.root, st, now_ts=int(time.time())), [])
        lines = devteam.stall_lines(self.root, st, now_ts=int(time.time()))
        self.assertEqual(lines, ['LANE DOWN T01: api said "boom" now — SendMessage that agent "continue"'])

    def test_an_error_nothing_followed_for_a_minute_is_down_however_long_the_lane_ran(self):
        # the real shape: `error` before `response`, no finishReason, a multi-MiB request before both
        self.inflight(ago_min=STALL_MIN * 4)
        self.write_log([rec(pad=3_000_000), rec(error="[1308][Usage limit reached for 5 hour]", pad=3_000_000)],
                       ago_s=120)
        st = devteam.load_state(self.root)
        self.assertEqual(devteam.stalled_lanes(self.root, st, now_ts=int(time.time())), [])
        lines = devteam.stall_lines(self.root, st, now_ts=int(time.time()))
        self.assertEqual(lines, ["LANE DOWN T01: [1308][Usage limit reached for 5 hour] — "
                                 "SendMessage that agent \"continue\""])

    def test_an_error_younger_than_the_grace_is_not_reported_yet(self):
        self.inflight(ago_min=STALL_MIN * 4)
        self.write_log([rec(), rec(error="terminal stream error")], ago_s=20)   # the harness may retry it
        st = devteam.load_state(self.root)
        self.assertEqual(devteam.stall_lines(self.root, st, now_ts=int(time.time())), [])
        self.assertEqual(devteam.stalled_lanes(self.root, st, now_ts=int(time.time())), [])

    def test_a_finished_turn_in_a_multi_mib_record_is_seen(self):
        self.inflight(ago_min=STALL_MIN * 4)
        self.write_log([rec(), rec(finish="stop", pad=3_000_000)], ago_s=120)   # past the 2 MiB first window
        st = devteam.load_state(self.root)
        act = devteam.lane_activity(self.root, st["slices"]["T01"])
        self.assertTrue(act["ended"])
        self.assertEqual(act["calls"], 2)
        self.assertEqual(act["error"], "")

    def test_a_truncated_output_ends_the_turn_too(self):
        self.inflight(ago_min=STALL_MIN * 4)
        self.write_log([rec(), rec(finish="length")], ago_s=120)    # hit the output cap: no tool calls follow
        st = devteam.load_state(self.root)
        lines = devteam.stall_lines(self.root, st, now_ts=int(time.time()))
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("LANE IDLE T01: its turn ended", lines[0])

    def test_lane_down_error_is_truncated_and_unescaped(self):
        self.inflight(ago_min=STALL_MIN * 4)
        self.write_log([rec(error='x' * 100 + ' with "quotes"' + 'y' * 100)], ago_s=120)
        st = devteam.load_state(self.root)
        lines = devteam.stall_lines(self.root, st, now_ts=int(time.time()))
        self.assertTrue(lines[0].startswith("LANE DOWN T01: "), lines)
        body = lines[0][len("LANE DOWN T01: "):].split(" — ", 1)[0]
        self.assertLessEqual(len(body), 160)
        self.assertIn('with "quotes"', body)

    def test_turn_ended_without_marker_is_idle_then_stalled(self):
        self.inflight(ago_min=STALL_MIN * 4)
        path = self.write_log([rec(), rec(finish="stop")], ago_s=2 * 60 + 30)   # margin: floor secs
        st = devteam.load_state(self.root)
        lines = devteam.stall_lines(self.root, st, now_ts=int(time.time()))
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("LANE IDLE T01: its turn ended 2 min ago with no marker", lines[0])
        self.assertIn("forgot devteam.py done", lines[0])
        self.assertEqual(devteam.stalled_lanes(self.root, st, now_ts=int(time.time())), [])
        os.utime(path, (time.time() - (STALL_MIN + 1) * 60, time.time() - (STALL_MIN + 1) * 60))
        st = devteam.load_state(self.root)
        self.assertEqual(devteam.stalled_lanes(self.root, st, now_ts=int(time.time())), [("T01", 40)])
        lines = devteam.stall_lines(self.root, st, now_ts=int(time.time()))
        self.assertIn("STALLED? T01: in flight 40 min with no .done/.blocked marker", lines[0])

    def test_offset_and_calls_grow_across_wakes_without_double_counting(self):
        self.inflight()
        path = self.write_log([rec(), rec(), rec()], ago_s=60)
        st = devteam.load_state(self.root)
        s = st["slices"]["T01"]
        act = devteam.lane_activity(self.root, s)
        self.assertEqual(act["calls"], 3)
        self.assertEqual(s["lane_calls"], 3)
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(rec() + rec(finish="stop"))
        act = devteam.lane_activity(self.root, s)          # same slice dict: reads only the tail
        self.assertEqual(act["calls"], 5)
        self.assertEqual(s["lane_calls"], 5)
        self.assertTrue(act["ended"])
        st2 = devteam.load_state(self.root)                # persisted state keeps the same count
        act = devteam.lane_activity(self.root, st2["slices"]["T01"])
        self.assertEqual(act["calls"], 5)
        self.assertEqual(st2["slices"]["T01"]["lane_log_offset"], s["lane_log_offset"])

    def test_truncated_final_line_counts_as_not_ended(self):
        self.inflight(ago_min=STALL_MIN * 4)
        path = self.rollout / "model-io-sess-lane-1.jsonl"
        path.write_text(rec() + rec() + '{"startedAt":"now","response":{"finish":"', encoding="utf-8")
        os.utime(path, (time.time() - 30, time.time() - 30))
        st = devteam.load_state(self.root)
        s = st["slices"]["T01"]
        act = devteam.lane_activity(self.root, s)
        self.assertFalse(act["ended"])
        self.assertEqual(act["error"], "")
        self.assertEqual(act["calls"], 2)                  # only complete lines count
        self.assertEqual(devteam.stalled_lanes(self.root, st, now_ts=int(time.time())), [])

    def test_last_response_wins_over_earlier_decoys(self):
        self.inflight(ago_min=STALL_MIN * 4)
        decoy = ('{"seq": 1, "response":{"finishReason":"stop"},'
                 ' "error":{"message":"old failure"}, "note": "request echo"}')
        self.write_log([decoy + "\n", rec(decoy=True)], ago_s=60)   # key-shaped text inside the request too
        st = devteam.load_state(self.root)
        act = devteam.lane_activity(self.root, st["slices"]["T01"])
        self.assertFalse(act["ended"])                     # the LAST record is mid-turn
        self.assertEqual(act["error"], "")
        self.assertEqual(act["calls"], 2)

    def test_overdue_budget_lite_strong_and_other(self):
        now_ts = int(time.time())
        self.inflight(agent="z-programmer-lite", ago_min=31)
        self.write_log([rec()], ago_s=30)                # OVERDUE needs the log's call count
        with mock.patch.dict(os.environ, {"DEVTEAM_LANE_BUDGET_MIN": ""}):   # un-neutralise
            lines = devteam.stall_lines(self.root, devteam.load_state(self.root), now_ts=now_ts)
        self.assertTrue(any("OVERDUE T01:" in ln and "budget 30m" in ln for ln in lines), lines)
        self.inflight(agent="z-programmer-strong", ago_min=74)
        with mock.patch.dict(os.environ, {"DEVTEAM_LANE_BUDGET_MIN": ""}):
            lines = devteam.stall_lines(self.root, devteam.load_state(self.root), now_ts=now_ts)
        self.assertFalse(any("OVERDUE" in ln for ln in lines), lines)
        self.inflight(agent="z-programmer-strong", ago_min=76)
        with mock.patch.dict(os.environ, {"DEVTEAM_LANE_BUDGET_MIN": ""}):
            lines = devteam.stall_lines(self.root, devteam.load_state(self.root), now_ts=now_ts)
        overdue = [ln for ln in lines if "OVERDUE" in ln]
        self.assertTrue(overdue and "budget 75m" in overdue[0], lines)
        self.inflight(agent="z-investigator", ago_min=46)
        with mock.patch.dict(os.environ, {"DEVTEAM_LANE_BUDGET_MIN": ""}):
            lines = devteam.stall_lines(self.root, devteam.load_state(self.root), now_ts=now_ts)
        overdue = [ln for ln in lines if "OVERDUE" in ln]
        self.assertTrue(overdue and "budget 45m" in overdue[0], lines)

    def test_env_override_wins_every_budget(self):
        self.inflight(agent="z-programmer-lite", ago_min=6)
        self.write_log([rec()], ago_s=30)
        st = devteam.load_state(self.root)
        with mock.patch.dict(os.environ, {"DEVTEAM_LANE_BUDGET_MIN": "5"}):
            lines = devteam.stall_lines(self.root, st, now_ts=int(time.time()))
        overdue = [ln for ln in lines if "OVERDUE" in ln]
        self.assertTrue(overdue and "budget 5m" in overdue[0], lines)
        self.assertIn('wrap up now: commit what passes and run devteam.py done', overdue[0])

    def test_no_recorded_session_keeps_the_old_behaviour(self):
        self.inflight(session="", ago_min=STALL_MIN + 4)
        st = devteam.load_state(self.root)
        now_ts = int(time.time())
        self.assertEqual(devteam.stalled_lanes(self.root, st, now_ts=now_ts), [("T01", 14)])
        lines = devteam.stall_lines(self.root, st, now_ts=now_ts)
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("STALLED? T01: in flight 14 min with no .done/.blocked marker", lines[0])
        self.assertIn("retry T01", lines[0])

    def test_claim_records_the_session_from_the_environment(self):
        s = self.inflight(session="", ago_min=1)
        os.chdir(s["worktree"])                          # a lane claims from inside its worktree
        self.addCleanup(os.chdir, self.repo)
        with mock.patch.dict(os.environ, {"ZCODE_SESSION_ID": "sess-lane-9",
                                          "CLAUDE_CODE_SESSION_ID": ""}):
            with contextlib.redirect_stdout(io.StringIO()):
                devteam.cmd_claim(argparse.Namespace(id="T01", force=False))
        record = devteam.read_claim(self.root, "T01")
        self.assertEqual(record["session"], "sess-lane-9")
        st = devteam.load_state(self.root)
        self.assertIsNone(st["slices"]["T01"]["lane_session"])   # still what dispatch wrote: not the lane's
        devteam.lane_activity(self.root, st["slices"]["T01"])   # the next wake hydrates from the claim
        self.assertEqual(st["slices"]["T01"]["lane_session"], "sess-lane-9")

    def test_a_stopped_agent_is_reported_as_stopped_not_down(self):
        # what ZCode writes when the Conductor TaskStops a lane: real logs end on this record
        self.inflight(ago_min=STALL_MIN * 4)
        self.write_log([rec(), rec(error="Background agent task stopped.: agent_123")], ago_s=120)
        st = devteam.load_state(self.root)
        lines = devteam.stall_lines(self.root, st, now_ts=int(time.time()))
        self.assertEqual(lines, ['LANE STOPPED T01: the agent was stopped — '
                                 '`python3 %s retry T01`, or SendMessage that agent "continue" to resume it'
                                 % devteam.q(st["script"])])

    def test_a_redispatch_starts_a_new_lane_not_the_old_log(self):
        self.inflight(session="", ago_min=STALL_MIN * 4)
        self.write_log([rec(error="Background agent task stopped.: agent_123")], ago_s=120)
        st = devteam.load_state(self.root)
        s = st["slices"]["T01"]
        with open(devteam.claim_file(self.root, "T01"), "w", encoding="utf-8") as fh:
            json.dump({"id": "T01", "worktree": "w", "branch": "b", "base": "0", "session": "sess-lane-1"}, fh)
        self.assertIn("stopped", devteam.lane_activity(self.root, s)["error"])   # bound to the stopped lane
        self.inflight(session="")              # the Conductor retried the slice: a new lane, not yet claimed
        st = devteam.load_state(self.root)
        self.assertFalse(st["slices"]["T01"].get("lane_session"))   # the old session does not survive a dispatch
        self.assertFalse(devteam.claim_file(self.root, "T01").exists())
        self.assertEqual(devteam.stall_lines(self.root, st, now_ts=int(time.time())), [])

    def test_a_reclaim_under_another_session_reads_the_new_log(self):
        self.inflight(ago_min=STALL_MIN * 4)
        self.write_log([rec(error="Background agent task stopped.: agent_123")], ago_s=120)
        st = devteam.load_state(self.root)
        s = st["slices"]["T01"]
        devteam.lane_activity(self.root, s)                  # bound to the stopped lane's log
        self.assertIn("stopped", devteam.lane_activity(self.root, s)["error"])
        with open(devteam.claim_file(self.root, "T01"), "w", encoding="utf-8") as fh:
            json.dump({"id": "T01", "worktree": "w", "branch": "b", "base": "0", "session": "sess-lane-2"}, fh)
        self.write_log([rec()], ago_s=30, session="sess-lane-2")   # the resumed agent runs under a new session
        act = devteam.lane_activity(self.root, s)
        self.assertEqual((s["lane_session"], act["calls"], act["error"]), ("sess-lane-2", 1, ""))


if __name__ == "__main__":
    unittest.main()
