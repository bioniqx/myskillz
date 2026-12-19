"""Router shared by every glm skill. The script's lines are binding."""
import importlib.util
import inspect
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
HANDOFF = os.path.join(HERE, "..", "handoff.py")
CHECK_SPEC = os.path.join(HERE, "..", "..", "z-idea-to-spec", "scripts", "check_spec.py")


def _load_handoff_module():
    """The canonical handoff.py lives in _shared/, not on the default path."""
    spec = importlib.util.spec_from_file_location(
        "handoff", os.path.join(HERE, "..", "handoff.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


handoff = _load_handoff_module()

SESSION_VARS = ("ZCODE_SESSION_ID", "CLAUDE_CODE_SESSION_ID", "CLAUDE_SESSION_ID")


def session_id():
    for name in SESSION_VARS:
        value = (os.environ.get(name) or "").strip()
        if value:
            return value
    return ""


def stamp_text(kind):
    """A fresh-format stamp the way handoff.write_mode_stamp writes it."""
    session = session_id()
    if session:
        return "%s %d %s\n" % (kind, int(time.time()), session)
    return "%s %d\n" % (kind, int(time.time()))


def fresh_chain(**extra):
    """A fresh-format chain.json body, bound to this test session."""
    body = {"continue": True, "mode": "fast", "ts": int(time.time())}
    session = session_id()
    if session:
        body["session"] = session
    body.update(extra)
    return body


def run(args, stdin=""):
    proc = subprocess.run(
        [sys.executable, HANDOFF] + args,
        input=stdin, capture_output=True, text=True, timeout=30)
    return proc.returncode, proc.stdout


class RouteTests(unittest.TestCase):
    def test_feature_stays_in_brainstorming(self):
        rc, out = run(["route", "--self", "z-brainstorming"],
                      "add a login endpoint to the existing api")
        self.assertEqual(rc, 0)
        self.assertIn("STAY z-brainstorming", out)
        self.assertIn("RESULT route action=stay", out)
        self.assertIn("GUARD cite:", out)
        self.assertIn("GUARD flash:", out)
        self.assertIn("deepseek-flash", out)
        self.assertIn("GUARD schema:", out)

    def test_traceback_leaves_brainstorming(self):
        rc, out = run(["route", "--self", "z-brainstorming"],
                      "the login tests fail with a traceback")
        self.assertEqual(rc, 0)
        self.assertIn("HANDOFF z-systematic-debugging", out)
        self.assertIn("TELL: $z-systematic-debugging", out)
        self.assertIn("FROM-LINE: From: z-brainstorming,z-systematic-debugging", out)

    def test_same_bug_stays_in_debugging(self):
        _rc, out = run(["route", "--self", "z-systematic-debugging"],
                       "the login tests fail with a traceback")
        self.assertIn("STAY z-systematic-debugging", out)

    def test_dev_team_keeps_a_fix_and_hands_off_a_bare_failure(self):
        _rc, stay = run(["route", "--self", "z-dev-team"], "fix the failing test in login")
        self.assertIn("STAY z-dev-team", stay)
        _rc, go = run(["route", "--self", "z-dev-team"],
                      "the login tests fail with a traceback")
        self.assertIn("HANDOFF z-systematic-debugging", go)

    def test_docs_skill_bounces_a_feature(self):
        _rc, out = run(["route", "--self", "z-doc-generator"], "add a login endpoint")
        self.assertIn("HANDOFF z-brainstorming", out)

    def test_docs_skill_keeps_a_readme(self):
        _rc, out = run(["route", "--self", "z-doc-generator"], "please update the README")
        self.assertIn("STAY z-doc-generator", out)

    def test_readme_plus_feature_stays_in_brainstorming(self):
        _rc, out = run(["route", "--self", "z-brainstorming"],
                       "add a settings page and update the readme")
        self.assertIn("STAY z-brainstorming", out)

    def test_cycle_stays(self):
        _rc, out = run(
            ["route", "--self", "z-dev-team"],
            "From: z-brainstorming,z-systematic-debugging\n"
            "the login tests fail with a traceback")
        self.assertIn("STAY z-dev-team", out)
        self.assertIn("already in this chain", out)

    def test_third_skill_cannot_hand_off_again(self):
        _rc, out = run(
            ["route", "--self", "z-doc-generator"],
            "From: z-brainstorming,z-dev-team\nwrite a commit message")
        self.assertIn("STOP cap", out)
        self.assertIn("RESULT route action=stop name=cap", out)

    def test_no_bugs_stays(self):
        _rc, out = run(["route", "--self", "z-brainstorming"],
                       "confirm there are no bugs in the export")
        self.assertIn("STAY z-brainstorming", out)


class NextTests(unittest.TestCase):
    def test_plan_ready_goes_to_dev_team(self):
        rc, out = run(["next", "--self", "z-writing-plans", "--event", "plan-ready"])
        self.assertEqual(rc, 0)
        self.assertIn("HANDOFF z-dev-team", out)
        self.assertIn("RESULT next action=handoff name=z-dev-team", out)

    def test_unknown_event_stays_and_lists_events(self):
        _rc, out = run(["next", "--self", "z-writing-plans", "--event", "ship-it"])
        self.assertIn("STAY z-writing-plans", out)
        self.assertIn("plan-ready", out)
        self.assertIn("RESULT next action=stay", out)

    def test_exit_respects_the_cap(self):
        _rc, out = run(
            ["next", "--self", "z-writing-plans", "--event", "plan-ready"],
            "From: z-brainstorming,z-idea-to-spec\n")
        self.assertIn("STOP cap", out)


class CallTests(unittest.TestCase):
    def test_doc_generator_can_call_debugging(self):
        rc, out = run(
            ["call", "--self", "z-doc-generator", "--to", "z-systematic-debugging",
             "--why", "the docs found a defect"],
            "")
        self.assertEqual(rc, 0)
        self.assertIn("HANDOFF z-systematic-debugging", out)
        self.assertIn("TELL: $z-systematic-debugging", out)
        self.assertIn("the docs found a defect", out)
        self.assertIn("RESULT call action=handoff name=z-systematic-debugging", out)

    def test_call_outside_the_ring_stays(self):
        _rc, out = run(["call", "--self", "z-dev-team", "--to", "z-idea-to-spec"])
        self.assertIn("STAY z-dev-team", out)
        self.assertIn("outside the seven-skill ring", out)
        self.assertIn("RESULT call action=stay", out)

    def test_call_respects_the_cap(self):
        _rc, out = run(
            ["call", "--self", "z-doc-generator", "--to", "z-dev-team"],
            "From: z-brainstorming,z-writing-plans\n")
        self.assertIn("STOP cap", out)

    def test_call_refuses_a_cycle(self):
        _rc, out = run(
            ["call", "--self", "z-dev-team", "--to", "z-brainstorming"],
            "From: z-brainstorming\n")
        self.assertIn("STAY z-dev-team", out)
        self.assertIn("already in this chain", out)

    def test_idea_to_spec_cannot_use_call(self):
        rc, out = run(["call", "--self", "z-idea-to-spec", "--to", "z-dev-team"])
        self.assertEqual(rc, 2)
        self.assertIn("RESULT call action=stop name=usage", out)


class BorrowTests(unittest.TestCase):
    def test_agents_lists_borrow_and_engine(self):
        rc, out = run(["agents"])
        self.assertEqual(rc, 0)
        self.assertIn("BORROW z-explorer owner=z-brainstorming", out)
        self.assertIn("ENGINE z-programmer-lite owner=z-dev-team", out)
        self.assertIn("RESULT agents borrow=", out)

    def test_borrow_prints_a_dispatch(self):
        rc, out = run(["borrow", "--self", "z-writing-plans", "--agent", "z-explorer"])
        self.assertEqual(rc, 0)
        self.assertIn("AGENT z-explorer", out)
        self.assertIn("SUBAGENT_TYPE z-explorer", out)
        self.assertIn("PROMPT:", out)
        self.assertIn("Question:", out)
        self.assertIn("RESULT borrow action=agent name=z-explorer", out)
        self.assertFalse(any(line.startswith("HANDOFF ") for line in out.splitlines()))

    def test_engine_agent_hands_off_to_its_owner(self):
        rc, out = run(
            ["borrow", "--self", "z-doc-generator", "--agent", "z-programmer-strong"])
        self.assertEqual(rc, 0)
        self.assertIn("HANDOFF z-dev-team", out)
        self.assertIn("RESULT borrow action=handoff name=z-dev-team", out)
        self.assertNotIn("AGENT z-programmer-strong", out)

    def test_owner_does_not_borrow_its_own_agent(self):
        _rc, out = run(["borrow", "--self", "z-dev-team", "--agent", "z-programmer-lite"])
        self.assertIn("STAY z-dev-team", out)
        self.assertIn("you own z-programmer-lite", out)

    def test_unknown_agent_lists_names(self):
        _rc, out = run(["borrow", "--self", "z-brainstorming", "--agent", "z-nope"])
        self.assertIn("unknown agent", out)
        self.assertIn("z-rca-verifier", out)
        self.assertIn("RESULT borrow action=stay", out)


class OpenTests(unittest.TestCase):
    def run_at(self, args, stdin="", cwd=None, env=None):
        if cwd is None:
            # The prelude writes the mode stamp under the repo root; never in
            # this repository's own tree.
            cwd = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, cwd, True)
        proc = subprocess.run(
            [sys.executable, HANDOFF] + args,
            input=stdin, capture_output=True, text=True, timeout=60,
            cwd=cwd, env=env)
        return proc.returncode, proc.stdout, proc.stderr

    def binding_next(self, out):
        found = ""
        for line in out.splitlines():
            if line.startswith("NEXT:"):
                found = line
        return found

    def test_handoff_does_not_run_the_prelude(self):
        rc, out, _err = self.run_at(
            ["open", "--self", "z-brainstorming"],
            "the login tests fail with a traceback")
        self.assertEqual(rc, 0)
        self.assertIn("HANDOFF z-systematic-debugging", out)
        self.assertIn("OPEN: routed", out)
        self.assertNotIn("=== PRELUDE ===", out)
        self.assertNotIn("MODE ", out)

    def test_brainstorm_full_without_a_mode_word_defaults_to_fast(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        rc, out, err = self.run_at(
            ["open", "--self", "z-brainstorming"],
            "add a login endpoint to the existing api", cwd=root)
        self.assertEqual(rc, 0, err)
        self.assertIn("STAY z-brainstorming", out)
        self.assertIn("=== PRELUDE ===", out)
        self.assertIn("skill_dir:", out)
        self.assertIn("MODE fast", out)
        self.assertIn("Do not launch a design lane", out)
        self.assertIn("Do not write the eight-heading spec", out)
        self.assertIn("devteam.py start", out)
        self.assertNotIn("ASK", out)
        self.assertIn("OPEN: stay", out)
        # FAST merges pick, approval and the chain write into open itself.
        self.assertIn("DECISION pick=A auto=1", out)
        self.assertIn("RESULT approve yes", out)
        chain_json = os.path.join(root, ".brainstorm", "drafts", "chain.json")
        self.assertEqual(json.load(open(chain_json))["mode"], "fast")
        nxt = self.binding_next(out)
        self.assertIn("PACE fast", nxt)
        self.assertIn("ask.py fast already ran", nxt)
        # FAST owns its label: `PACE: full` is the lane chain's (R14 step 1).
        self.assertIn("\nPACE: fast\n", out)
        self.assertNotIn("\nPACE: full\n", out)
        # An open design choice has an owner in FAST: the model, not the user.
        self.assertIn("FAST decides, nobody is asked", nxt)
        self.assertIn("design choice the request leaves open is yours", nxt)
        mode_json = os.path.join(root, ".brainstorm", "drafts", "mode.json")
        self.assertEqual(json.load(open(mode_json))["mode"], "fast")

    def test_dev_team_stay_prints_scripts_dir(self):
        rc, out, _err = self.run_at(
            ["open", "--self", "z-dev-team"], "fix the failing test in login")
        self.assertEqual(rc, 0)
        self.assertIn("D=", out)
        self.assertIn("PACE: fast", out)
        self.assertIn("ceiling 10 turns", out)
        self.assertIn("z-dev-team/scripts", out.replace("\\", "/"))

    def test_pace_direct_is_one_file_and_login_stays_full(self):
        sys.path.insert(0, os.path.join(HERE, ".."))
        import handoff  # noqa: E402
        self.assertEqual(handoff.pace_of("fix the typo in src/app.py"), "direct")
        self.assertEqual(handoff.pace_of("make the empty state clearer"), "short")
        self.assertEqual(
            handoff.pace_of("add a login endpoint to the existing api"), "full")
        self.assertEqual(handoff.pace_of("please update the README"), "direct")
        self.assertEqual(handoff.pace_of("what does this function do?"), "full")
        self.assertEqual(handoff._doc_pace("document this repo"), "full")
        self.assertEqual(handoff._doc_pace("please update the README"), "direct")
        self.assertFalse(handoff._line_prefix(
            "MODE=INLINE\n+EMPTY_DIFF inside a file\n", "EMPTY_DIFF"))
        self.assertTrue(handoff._line_prefix("EMPTY_DIFF\n", "EMPTY_DIFF"))

    def test_brainstorm_direct_does_not_ask_or_chain(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        rc, out, err = self.run_at(
            ["open", "--self", "z-brainstorming"],
            "fix the typo in src/app.py", cwd=root)
        self.assertEqual(rc, 0, err)
        self.assertIn("PACE: direct", out)
        self.assertNotIn("MODE ask", out)
        self.assertIn("Do not write a spec", out)
        self.assertIn("fast-done", out)
        self.assertIn("After the real check passes", out)
        self.assertIn("z-dev-team", out)
        self.assertIn("Do not launch a lane", out)
        # A too-small pace is not a stop: the NEXT line names the owner of a
        # design choice and the way out.
        nxt = self.binding_next(out)
        self.assertIn("FAST decides, nobody is asked", nxt)
        self.assertIn("Take the PACE fast route in this same turn", nxt)
        self.assertIn("fast-done", nxt)

    def test_the_in_session_paces_name_the_real_check(self):
        # Written code is done only when the real check passed: each pace that
        # works in this session ends with a fast-done that runs that check.
        cases = (("z-brainstorming", "fix the typo in src/app.py", "direct"),
                 ("z-brainstorming", "make the empty state clearer", "short"),
                 ("z-dev-team", "fix the typo in src/app.py", "direct"))
        for skill, text, pace in cases:
            with self.subTest(skill=skill, pace=pace):
                root = tempfile.mkdtemp()
                self.addCleanup(shutil.rmtree, root, True)
                subprocess.run(["git", "init", "-q"], cwd=root, check=True)
                rc, out, err = self.run_at(["open", "--self", skill], text, cwd=root)
                self.assertEqual(rc, 0, err)
                self.assertIn("\nPACE: %s\n" % pace, out)
                nxt = self.binding_next(out)
                self.assertIn("After the real check passes", nxt)
                self.assertIn(
                    "fast-done --check <the command that proves the change works for real",
                    nxt)
                self.assertIn("Written code is not done", nxt)
                self.assertIn(
                    "After the real check passes, and not before, run this "
                    "handoff.py fast-done --check <the command that proves the "
                    "change works for real: the test command, and the app, CLI "
                    "or page when the change has one> --message-file <msg> "
                    "--gitlab-file <note> -- <paths this task changed>. "
                    "fast-done runs the check and commits nothing when it does "
                    "not pass. Written code is not done until that check passed "
                    "in this session.", nxt)
                self.assertNotIn("After that test passes", nxt)
                self.assertNotIn("After those tests pass", nxt)

    def test_brainstorm_short_decides_and_does_not_stop(self):
        # The pace two real sessions got before they stopped for a design approval.
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        rc, out, err = self.run_at(
            ["open", "--self", "z-brainstorming"],
            "toi muon du quay vai vong thi RTP van la 96", cwd=root)
        self.assertEqual(rc, 0, err)
        self.assertIn("\nPACE: short\n", out)
        nxt = self.binding_next(out)
        self.assertIn("FAST decides, nobody is asked", nxt)
        self.assertIn("a wish is a request to build", nxt)
        self.assertIn("Take the PACE fast route in this same turn", nxt)
        self.assertIn("devteam.py start", nxt)
        self.assertNotIn("fact lanes", nxt)

    def test_dev_team_short_writes_a_one_shot_pace_file(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        rc, out, err = self.run_at(
            ["open", "--self", "z-dev-team"],
            "make the empty state clearer", cwd=root)
        self.assertEqual(rc, 0, err)
        self.assertIn("PACE: short", out)
        self.assertIn("Do not launch z-team-leader", out)
        pace = os.path.join(root, ".claude", "dev-team", "pace")
        self.assertTrue(os.path.isfile(pace))
        with open(pace, encoding="utf-8") as fh:
            self.assertTrue(fh.read().startswith("short "))
        self.assertIn("one devteam start", out)
        self.assertNotIn("Do not call next until a lane has finished", out)

    def test_fast_chain_skips_lanes_and_marks_dev_team(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        rc, out, err = self.run_at(
            ["open", "--self", "z-brainstorming"],
            "FAST: build a new billing service", cwd=root)
        self.assertEqual(rc, 0, err)
        self.assertIn("PACE fast", out)
        self.assertNotIn("fact lanes", out)
        self.assertIn("Do not launch a design lane", out)
        self.assertIn("Do not call z-writing-plans", out)
        self.assertIn("Do not commit in this step", out)
        chain_dir = os.path.join(root, ".brainstorm", "drafts")
        os.makedirs(chain_dir, exist_ok=True)
        with open(os.path.join(chain_dir, "chain.json"), "w", encoding="utf-8") as fh:
            json.dump(fresh_chain(), fh)
        rc, out, err = self.run_at(
            ["open", "--self", "z-dev-team"],
            "build the settings page", cwd=root)
        self.assertEqual(rc, 0, err)
        self.assertIn("PACE: fast", out)
        self.assertIn("fast-done", out)
        self.assertIn("After devteam finish succeeds", out)
        pace = os.path.join(root, ".claude", "dev-team", "pace")
        with open(pace, encoding="utf-8") as fh:
            self.assertTrue(fh.read().startswith("fast "))

    def test_a_vietnamese_phrase_that_denies_a_bug_is_not_a_bug_report(self):
        # The router knows "no bug" in English; "khong co bug" is the same denial.
        rc, out = run(["route", "--self", "z-brainstorming"],
                      "SLOW mode. Ket qua cuoi cung la khong co bat cu bug nao.")
        self.assertEqual(rc, 0)
        self.assertIn("STAY z-brainstorming", out)

    def test_a_vietnamese_bug_report_still_leaves_for_debugging(self):
        rc, out = run(["route", "--self", "z-brainstorming"],
                      "sua bug dang nhap: khong luu duoc mat khau")
        self.assertEqual(rc, 0)
        self.assertIn("HANDOFF z-systematic-debugging", out)

    def test_debug_stay_prints_s_and_does_not_probe(self):
        rc, out, _err = self.run_at(
            ["open", "--self", "z-systematic-debugging"],
            "the login tests fail with a traceback")
        self.assertEqual(rc, 0)
        self.assertIn("S=", out)
        self.assertIn("debug_tool.py probe", out)
        self.assertNotIn("LANE:", out)
        # Without a repro command the FAST branch used to print the SLOW procedure.
        last = [line for line in out.splitlines() if line.startswith("NEXT:")][-1]
        self.assertTrue(last.startswith("NEXT: PACE "), last)
        self.assertNotIn("PACE: slow", out)
        self.assertNotIn("hypotheses", last)

    def test_plans_without_spec_does_not_brief(self):
        rc, out, _err = self.run_at(
            ["open", "--self", "z-writing-plans"],
            "write the implementation plan for the spec")
        self.assertEqual(rc, 0)
        self.assertIn("TOOL:", out)
        self.assertIn("plan_tool.py", out)
        self.assertIn("re-run open --spec", out)
        self.assertNotIn("=== SPEC", out)

    def test_bad_base_does_not_gather(self):
        rc, out, _err = self.run_at(
            ["open", "--self", "z-git-diff-summary", "--base=-evil"],
            "summarize my changes vs main")
        self.assertEqual(rc, 0)
        self.assertIn("WARN_BASE_ARG_IGNORED", out)
        self.assertNotIn("MODE=", out)

    def test_doc_stay_runs_recon_in_the_given_cwd(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        with open(os.path.join(root, "hello.py"), "w", encoding="utf-8") as fh:
            fh.write("print('hi')\n")
        subprocess.run(["git", "add", "hello.py"], cwd=root, check=True)
        subprocess.run(
            ["git", "-c", "user.email=t@t", "-c", "user.name=t",
             "-c", "commit.gpgsign=false", "commit", "-q", "-m", "init"],
            cwd=root, check=True)
        state = os.path.join(root, "state")
        env = os.environ.copy()
        env["DOCGEN_STATE_DIR"] = state
        rc, out, err = self.run_at(
            ["open", "--self", "z-doc-generator"],
            "please update the README", cwd=root, env=env)
        self.assertEqual(rc, 0, err)
        self.assertIn("OPEN: stay", out)
        self.assertIn("HEAD:", out)
        self.assertIn("hello.py", out)
        self.assertIn("PACE: direct", out)
        self.assertIn("No writer agent", out)

    def test_empty_stdin_does_not_run_the_prelude(self):
        rc, out, _err = self.run_at(["open", "--self", "z-brainstorming"], "  \n")
        self.assertEqual(rc, 0)
        self.assertIn("OPEN: empty", out)
        self.assertNotIn("=== PRELUDE ===", out)
        self.assertNotIn("STAY ", out)

    def test_gather_not_a_repo_does_not_say_write_the_summary(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        rc, out, err = self.run_at(
            ["open", "--self", "z-git-diff-summary"],
            "summarize the branch", cwd=root)
        self.assertEqual(rc, 0, err)
        self.assertIn("NOT_A_REPO", out)
        self.assertIn("PACE: direct", out)
        self.assertIn("one line and stop", out)
        self.assertNotIn("write the summary", out)
        self.assertNotIn("Part 1", out)

    def test_a_stale_slow_stamp_is_dropped_with_a_note(self):
        # 2026-12-01: a plain request must not inherit an old-format SLOW
        # stamp; the drop is said out loud, never silent.
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        state = os.path.join(root, ".claude", "dev-team")
        os.makedirs(state)
        with open(os.path.join(state, "mode"), "w", encoding="utf-8") as fh:
            fh.write("slow %d\n" % (int(time.time()) - 2 * 86400))
        rc, out, err = self.run_at(
            ["open", "--self", "z-dev-team"],
            "fix the failing test in login", cwd=root)
        self.assertEqual(rc, 0, err or out)
        self.assertIn("NOTE: a SLOW stamp", out)
        self.assertIn("was not carried over", out)
        self.assertIn("PACE: fast", out)
        with open(os.path.join(state, "mode"), encoding="utf-8") as fh:
            self.assertTrue(fh.readline().startswith("fast "))

    def test_audit_existing_dir_does_not_say_write_the_checklist(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        spec = os.path.join(root, "req.md")
        with open(spec, "w", encoding="utf-8") as fh:
            fh.write("The button must save.\n")
        os.makedirs(os.path.join(root, ".audit"))
        with open(os.path.join(root, ".audit", "config.json"), "w", encoding="utf-8") as fh:
            fh.write("{}\n")
        rc, out, err = self.run_at(
            ["open", "--self", "z-requirements-code-audit", "--spec", spec],
            "gaps between spec and code", cwd=root)
        self.assertEqual(rc, 0, err)
        self.assertIn("ERR:", out)
        self.assertIn("prelude failed", out)
        self.assertNotIn("write the checklist", out)

    def test_audit_short_spec_without_a_key_says_dispatch_the_batches(self):
        # audit 2026-11-25: the brief pads its lane label ("lane      agent"); the NEXT must
        # still take the agent-lane branch instead of the api-lane "do not dispatch" text.
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        spec = os.path.join(root, "req.md")
        with open(spec, "w", encoding="utf-8") as fh:
            fh.write("The button must save.\n")
        home = os.path.join(root, "home")
        os.makedirs(home)
        env = {"HOME": home, "PATH": os.environ.get("PATH", ""), "GLM_FLASH": "glm",
               "PYTHONDONTWRITEBYTECODE": "1"}
        rc, out, err = self.run_at(
            ["open", "--self", "z-requirements-code-audit", "--spec", spec],
            "find gaps between the spec and the code", cwd=root, env=env)
        self.assertEqual(rc, 0, err)
        self.assertRegex(out, r"(?m)^lane\s+agent\b")
        nxt = self.binding_next(out)
        self.assertIn("dispatch every printed batch in one message", nxt)
        self.assertNotIn("Do not dispatch a subagent", nxt)

    def test_fast_next_skips_the_spec_and_starts_one_slice(self):
        # The eight-heading spec and z-writing-plans repeat the slice. The
        # test the engine re-runs is the check that stays.
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        rc, out, err = self.run_at(
            ["open", "--self", "z-brainstorming"],
            "add a login endpoint to the existing api", cwd=root)
        self.assertEqual(rc, 0, err)
        nxt = self.binding_next(out)
        self.assertIn("PACE fast", nxt)
        self.assertIn("Do not write the eight-heading spec", nxt)
        self.assertIn("Do not call z-writing-plans", nxt)
        self.assertIn("devteam.py start", nxt)
        self.assertIn("one behavior", nxt)
        self.assertIn("engine re-runs them", nxt)

    def test_unknown_self_is_usage(self):
        rc, out, _err = self.run_at(["open", "--self", "z-nope"], "hi")
        self.assertEqual(rc, 2)
        self.assertIn("RESULT open action=stop name=usage", out)


class SlowModeTests(unittest.TestCase):
    """A SLOW request takes the SLOW branch in every one of the seven skills."""

    def git_root(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=root, check=True)
        for key, value in (
                ("user.email", "t@t"), ("user.name", "t"),
                ("commit.gpgsign", "false")):
            subprocess.run(["git", "config", key, value], cwd=root, check=True)
        return root

    def commit(self, root, name, body):
        with open(os.path.join(root, name), "w", encoding="utf-8") as fh:
            fh.write(body)
        subprocess.run(["git", "add", name], cwd=root, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "add %s" % name],
                       cwd=root, check=True)

    def run_at(self, root, args, stdin="", env=None):
        proc = subprocess.run(
            [sys.executable, HANDOFF] + args,
            input=stdin, capture_output=True, text=True, timeout=90,
            cwd=root, env=env)
        return proc.returncode, proc.stdout, proc.stderr

    def binding_next(self, out):
        found = ""
        for line in out.splitlines():
            if line.startswith("NEXT:"):
                found = line
        return found

    def assert_slow(self, root, out, err):
        nxt = self.binding_next(out)
        self.assertTrue(nxt.startswith("NEXT:"), err or out)
        self.assertIn("PACE: slow", nxt)
        # 2026-11-27: SLOW decides. The contract sentence ends every SLOW NEXT
        # line, and nothing in it asks the user or waits for a reply.
        self.assertIn("SLOW decides: quality first, nobody is asked", nxt)
        self.assertNotIn("SLOW asks", nxt)
        self.assertNotIn("wait for the reply", nxt)
        self.assertNotIn("read fast.md", nxt)
        stamp = os.path.join(root, ".claude", "dev-team", "mode")
        with open(stamp, encoding="utf-8") as fh:
            self.assertTrue(fh.readline().startswith("slow "))
        pace = os.path.join(root, ".claude", "dev-team", "pace")
        self.assertFalse(os.path.exists(pace))

    def test_brainstorming_slow_full(self):
        root = self.git_root()
        rc, out, err = self.run_at(
            root, ["open", "--self", "z-brainstorming"],
            "SLOW. Add a login endpoint to the existing api")
        self.assertEqual(rc, 0, err)
        self.assertIn("MODE slow", out)
        self.assertIn("PACE: slow", out)
        self.assert_slow(root, out, err)
        self.assertIn("fact lanes", self.binding_next(out))
        # A design-only request stops before the order to chain (review, 2026-11-27).
        nxt = self.binding_next(out)
        self.assertLess(nxt.index("stops after its answer or its spec"),
                        nxt.index("handoff.py next"))
        mode_json = os.path.join(root, ".brainstorm", "drafts", "mode.json")
        self.assertEqual(json.load(open(mode_json))["mode"], "slow")

    def test_dev_team_slow_full_forces_the_engine_path(self):
        root = self.git_root()
        rc, out, err = self.run_at(
            root, ["open", "--self", "z-dev-team"],
            "SLOW. Fix the billing bug across the repo")
        self.assertEqual(rc, 0, err)
        self.assert_slow(root, out, err)
        self.assertIn("route-first rule", self.binding_next(out))
        self.assertIn("strict", self.binding_next(out))

    def test_dev_team_slow_direct_stays_in_session(self):
        root = self.git_root()
        rc, out, err = self.run_at(
            root, ["open", "--self", "z-dev-team"],
            "SLOW. Fix the typo in src/app.py")
        self.assertEqual(rc, 0, err)
        self.assert_slow(root, out, err)
        self.assertIn("Width direct", self.binding_next(out))
        self.assertIn("mutant", self.binding_next(out))
        self.assertNotIn("devteam start", self.binding_next(out))

    def test_writing_plans_slow_never_takes_the_inline_path(self):
        root = self.git_root()
        spec = os.path.join(root, "spec.md")
        with open(spec, "w", encoding="utf-8") as fh:
            fh.write("The button must save the form.\n")
        rc, out, err = self.run_at(
            root, ["open", "--self", "z-writing-plans", "--spec", spec],
            "SLOW. Write the implementation plan for the spec")
        self.assertEqual(rc, 0, err)
        self.assert_slow(root, out, err)
        self.assertIn("build", self.binding_next(out))
        self.assertIn("slow-done --summary-file", self.binding_next(out))
        self.assertNotIn("PACE: short", out)
        self.assertNotIn("inline path: one write", self.binding_next(out))

    def test_audit_slow_ignores_the_short_checklist_path(self):
        root = self.git_root()
        spec = os.path.join(root, "req.md")
        with open(spec, "w", encoding="utf-8") as fh:
            fh.write("The button must save.\n")
        rc, out, err = self.run_at(
            root, ["open", "--self", "z-requirements-code-audit",
                   "--spec", spec],
            "SLOW. Audit the code against the spec")
        self.assertEqual(rc, 0, err)
        self.assert_slow(root, out, err)
        self.assertIn("second judge", self.binding_next(out))
        self.assertIn("slow-done --summary-file", self.binding_next(out))
        self.assertNotIn("PACE: short", out)

    def test_debug_slow_without_cmd_names_the_slow_rules(self):
        root = self.git_root()
        rc, out, err = self.run_at(
            root, ["open", "--self", "z-systematic-debugging"],
            "SLOW. The login tests fail with a traceback")
        self.assertEqual(rc, 0, err)
        self.assert_slow(root, out, err)
        self.assertIn("stress.sh -n 200", self.binding_next(out))
        self.assertIn("falsifier", self.binding_next(out))

    def test_doc_slow_always_recons_then_claims(self):
        root = self.git_root()
        self.commit(root, "hello.py", "print('hi')\n")
        env = os.environ.copy()
        env["DOCGEN_STATE_DIR"] = os.path.join(root, "state")
        rc, out, err = self.run_at(
            root, ["open", "--self", "z-doc-generator"],
            "SLOW. Document this repo", env=env)
        self.assertEqual(rc, 0, err)
        self.assertIn("HEAD:", out)
        self.assertIn("hello.py", out)
        self.assert_slow(root, out, err)
        self.assertIn("claims.py", self.binding_next(out))
        self.assertIn("z-doc-reviewer", self.binding_next(out))
        self.assertNotIn("No writer agent", self.binding_next(out))

    def test_diff_slow_inline_goes_through_claims(self):
        root = self.git_root()
        self.commit(root, "app.py", "def add(a, b):\n    return a + b\n")
        with open(os.path.join(root, "app.py"), "a", encoding="utf-8") as fh:
            fh.write("\n\ndef sub(a, b):\n    return a - b\n")
        rc, out, err = self.run_at(
            root, ["open", "--self", "z-git-diff-summary"],
            "SLOW. Summarize the branch")
        self.assertEqual(rc, 0, err)
        self.assert_slow(root, out, err)
        self.assertIn("claims.py", self.binding_next(out))
        self.assertNotIn("Zero more tool calls", self.binding_next(out))

    def test_diff_summary_fan_out_slow_line_ends_with_slow_done(self):
        # The widest diff-summary width is its own NEXT line; it ends the task
        # like INLINE and READ do (review finding, 2026-11-27).
        root = self.git_root()
        self.commit(root, "base.txt", "base\n")
        subprocess.run(["git", "checkout", "-q", "-b", "feature"], cwd=root, check=True)
        for n in range(60):
            with open(os.path.join(root, "f%03d.txt" % n), "w", encoding="utf-8") as fh:
                fh.write("line\n" * 200)
        subprocess.run(["git", "add", "."], cwd=root, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "bulk"], cwd=root, check=True)
        env = dict(os.environ, GLM_GDS_NO_FETCH="1", GLM_GDS_READ_MAX="1000")
        rc, out, err = self.run_at(
            root, ["open", "--self", "z-git-diff-summary"],
            "SLOW. Summarize the branch", env=env)
        self.assertEqual(rc, 0, err)
        self.assertIn("MODE=FAN_OUT", out)
        self.assert_slow(root, out, err)
        self.assertIn("slow-done --summary-file", self.binding_next(out))

    def test_a_later_fast_message_restamps_fast(self):
        root = self.git_root()
        rc, out, err = self.run_at(
            root, ["open", "--self", "z-dev-team"],
            "SLOW. Fix the billing bug across the repo")
        self.assertEqual(rc, 0, err)
        rc, out, err = self.run_at(
            root, ["open", "--self", "z-dev-team"],
            "FAST. Fix the billing bug across the repo")
        self.assertEqual(rc, 0, err)
        self.assertIn("PACE: fast", out)
        self.assertIn("ceiling 10 turns", self.binding_next(out))
        self.assertNotIn("route-first rule", self.binding_next(out))
        self.assertNotIn("PACE: slow", out)
        self.assertNotIn("SLOW decides", self.binding_next(out))
        stamp = os.path.join(root, ".claude", "dev-team", "mode")
        with open(stamp, encoding="utf-8") as fh:
            self.assertTrue(fh.readline().startswith("fast "))

    def test_every_slow_line_that_ends_a_task_names_slow_done(self):
        # 2026-11-27: a SLOW run ends with its summary table under .done-slow,
        # so each skill's own last step carries the slow-done ending.
        cases = (
            ("z-brainstorming", [], "SLOW. Add a login endpoint to the existing api"),
            ("z-brainstorming", [], "SLOW. Fix the typo in src/app.py"),
            ("z-dev-team", [], "SLOW. Fix the billing bug across the repo"),
            ("z-dev-team", [], "SLOW. Fix the typo in src/app.py"),
            ("z-systematic-debugging", [], "SLOW. The login tests fail with a traceback"),
            ("z-doc-generator", [], "SLOW. Document this repo"),
        )
        for skill, extra, text in cases:
            with self.subTest(skill=skill, text=text):
                root = self.git_root()
                self.commit(root, "hello.py", "print('hi')\n")
                env = os.environ.copy()
                env["DOCGEN_STATE_DIR"] = os.path.join(root, "state")
                rc, out, err = self.run_at(
                    root, ["open", "--self", skill] + extra, text, env=env)
                self.assertEqual(rc, 0, err)
                self.assert_slow(root, out, err)
                self.assertIn("slow-done --summary-file", self.binding_next(out))


    def test_brainstorming_slow_full_goes_through_arena_then_chain(self):
        root = self.git_root()
        rc, out, err = self.run_at(
            root, ["open", "--self", "z-brainstorming"],
            "SLOW. Add a login endpoint to the existing api")
        self.assertEqual(rc, 0, err)
        nxt = self.binding_next(out)
        for token in ("arena-slow.md", "arena.py prepare", "arena.py run",
                      "run_in_background: true", "arena.py result",
                      "ask.py chain", "--arena", "slow-done --summary-file"):
            self.assertIn(token, nxt)
        self.assertNotIn("three drafters", nxt)
        self.assertNotIn("three breakers", nxt)
        # prepare reads these two saved inputs
        self.assertIn("Add a login endpoint",
                      open(os.path.join(root, ".brainstorm", "drafts",
                                        "request.txt"), encoding="utf-8").read())
        self.assertIn("skill_dir:",
                      open(os.path.join(root, ".brainstorm", "drafts",
                                        "context.txt"), encoding="utf-8").read())

    def test_brainstorming_slow_short_runs_a_small_arena_first(self):
        root = self.git_root()
        rc, out, err = self.run_at(
            root, ["open", "--self", "z-brainstorming"],
            "SLOW. make the empty state clearer")
        self.assertEqual(rc, 0, err)
        nxt = self.binding_next(out)
        for token in ("Width short", "arena.py prepare --agents 4",
                      "arena.py run --dir", "arena.py result",
                      "arena-slow.md", "Do not start the chain"):
            self.assertIn(token, nxt)
        self.assertNotIn("z-design-breaker", nxt)
        self.assertIn("replaces the attacker, the z-spot-reviewer pass", nxt)

    def test_dev_team_slow_skips_the_extra_reviewer_after_an_arena_chain(self):
        root = self.git_root()
        drafts = os.path.join(root, ".brainstorm", "drafts")
        os.makedirs(drafts)
        with open(os.path.join(drafts, "chain.json"), "w", encoding="utf-8") as fh:
            json.dump({"continue": True, "arena": True, "mode": "slow",
                       "source": "arena", "pick": "a001"}, fh)
        rc, out, err = self.run_at(
            root, ["open", "--self", "z-dev-team"],
            "SLOW. Fix the billing bug across the repo")
        self.assertEqual(rc, 0, err)
        nxt = self.binding_next(out)
        self.assertNotIn("z-code-reviewer", nxt)
        self.assertIn("slow-done --summary-file", nxt)
        # Without the arena chain the extra reviewer pass stays named.
        os.remove(os.path.join(drafts, "chain.json"))
        rc, out, err = self.run_at(
            root, ["open", "--self", "z-dev-team"],
            "SLOW. Fix the billing bug across the repo")
        self.assertEqual(rc, 0, err)
        self.assertIn("z-code-reviewer", self.binding_next(out))


class BrainstormModeTests(unittest.TestCase):
    """brainstorm_mode: mode.json wins, else the repo stamp, else an empty string."""

    def chdir_repo(self, *stamps):
        root = tempfile.mkdtemp(prefix="stamp-")
        self.addCleanup(shutil.rmtree, root, True)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(root)
        for rel, body in stamps:
            path = os.path.join(root, rel)
            os.makedirs(os.path.dirname(path))
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(body)

    def mode(self):
        sys.path.insert(0, os.path.join(HERE, ".."))
        import handoff
        return handoff.brainstorm_mode()

    def test_no_stamp_is_empty(self):
        self.chdir_repo()
        self.assertEqual(self.mode(), "")

    def test_brainstorm_mode_reads_the_brainstorm_stamp_first(self):
        self.chdir_repo((".brainstorm/drafts/mode.json", '{"mode": "fast"}\n'),
                        ("dev-team/mode", "slow 1\n"))
        self.assertEqual(self.mode(), "fast")

    def test_the_repo_stamp_is_read_when_mode_json_is_absent(self):
        with mock.patch.dict(os.environ, {"ZCODE_SESSION_ID": "s1"}):
            self.chdir_repo(
                ("dev-team/mode", "slow %d s1\n" % int(time.time())))
            self.assertEqual(self.mode(), "slow")

    def test_a_stale_or_foreign_slow_stamp_is_dropped(self):
        # A SLOW stamp without a session, next to a harness that has one, is
        # old format; a two-day-old stamp is stale. Neither carries over.
        stripped = {k: v for k, v in os.environ.items() if k not in SESSION_VARS}
        with mock.patch.dict(os.environ, stripped, clear=True):
            self.chdir_repo(
                ("dev-team/mode",
                 "slow %d\n" % (int(time.time()) - 2 * 86400)))
            self.assertEqual(self.mode(), "")
        with mock.patch.dict(os.environ, {"ZCODE_SESSION_ID": "s1"}):
            self.chdir_repo(("dev-team/mode", "slow %d s2\n" % int(time.time())))
            self.assertEqual(self.mode(), "")

    def test_a_stored_normal_is_empty(self):
        self.chdir_repo((".brainstorm/drafts/mode.json", '{"mode": "normal"}\n'))
        self.assertEqual(self.mode(), "")


def _note_files():
    msg = tempfile.NamedTemporaryFile("w", delete=False, encoding="utf-8")
    note = tempfile.NamedTemporaryFile("w", delete=False, encoding="utf-8")
    msg.write("Add the login retry limit\n\nCap retries at three.\n")
    note.write(
        "Cap login retries at three so a stuck client stops instead of looping.\n"
        "The new limit is covered by the login test.\n")
    msg.close()
    note.close()
    return msg.name, note.name


class FastDoneTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        for key, value in (
                ("user.email", "t@t"), ("user.name", "t"),
                ("commit.gpgsign", "false")):
            subprocess.run(
                ["git", "config", key, value], cwd=self.root, check=True)
        self.msg, self.note = _note_files()
        self.addCleanup(os.remove, self.msg)
        self.addCleanup(os.remove, self.note)

    def _done(self, paths, check="true"):
        args = ["fast-done"]
        if check is not None:
            args += ["--check", check]
        return run_at_cwd(
            args + ["--message-file", self.msg, "--gitlab-file", self.note,
                    "--"] + paths,
            self.root)

    def git(self, *args):
        return subprocess.run(["git"] + list(args), cwd=self.root,
                              capture_output=True, text=True)

    def change(self, name="app.py", body="print('hi')\n"):
        with open(os.path.join(self.root, name), "w", encoding="utf-8") as fh:
            fh.write(body)

    def no_head(self):
        """True while the fresh repository still has no commit."""
        return self.git("rev-parse", "--verify", "HEAD").returncode != 0

    def staged(self, *paths):
        return self.git("ls-files", "--", *paths).stdout.split()

    def next_lines(self, out):
        return [line for line in out.splitlines() if line.startswith("NEXT:")]

    def test_commits_only_the_named_file(self):
        path = os.path.join(self.root, "app.py")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("print('hi')\n")
        rc, out, err = self._done(["app.py"])
        self.assertEqual(rc, 0, err)
        self.assertIn("FAST-DONE committed", out)
        self.assertIn("COMMIT:", out)
        self.assertIn("Add the login retry limit", out)
        self.assertIn("GITLAB:", out)
        self.assertIn("Cap login retries", out)
        self.assertIn("Do not push", out)
        log = subprocess.run(
            ["git", "log", "-1", "--format=%s"], cwd=self.root,
            capture_output=True, text=True, check=True)
        self.assertEqual(log.stdout.strip(), "Add the login retry limit")
        status = subprocess.run(
            ["git", "status", "--porcelain"], cwd=self.root,
            capture_output=True, text=True, check=True)
        self.assertEqual(status.stdout.strip(), "")

    def test_second_run_does_not_commit_again(self):
        with open(os.path.join(self.root, "app.py"), "w", encoding="utf-8") as fh:
            fh.write("print('hi')\n")
        self.assertEqual(self._done(["app.py"])[0], 0)
        first = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=self.root,
            capture_output=True, text=True, check=True).stdout
        rc, out, err = self._done(["app.py"], check=None)
        self.assertEqual(rc, 0, err)
        self.assertIn("FAST-DONE already-committed", out)
        second = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=self.root,
            capture_output=True, text=True, check=True).stdout
        self.assertEqual(first, second)

    def test_trailer_and_secret_and_escape_do_not_commit(self):
        with open(self.msg, "w", encoding="utf-8") as fh:
            fh.write("Add the login retry limit\n\nCo-authored-by: Bot <b@b>\n")
        with open(os.path.join(self.root, "app.py"), "w", encoding="utf-8") as fh:
            fh.write("print('hi')\n")
        rc, out, _err = self._done(["app.py"])
        self.assertEqual(rc, 2)
        self.assertIn("trailer", out)
        log = subprocess.run(
            ["git", "rev-parse", "--verify", "HEAD"], cwd=self.root,
            capture_output=True, text=True)
        self.assertNotEqual(log.returncode, 0)
        with open(self.msg, "w", encoding="utf-8") as fh:
            fh.write("Add the login retry limit\n")
        with open(os.path.join(self.root, ".env"), "w", encoding="utf-8") as fh:
            fh.write("TOKEN=1\n")
        rc, out, _err = self._done([".env"])
        self.assertEqual(rc, 2)
        self.assertIn("secret", out)
        rc, out, _err = self._done(["../outside.py"])
        self.assertEqual(rc, 2)
        self.assertIn("FAIL path", out)

    def test_no_paths_prints_the_notes_and_does_not_commit(self):
        rc, out, err = self._done([])
        self.assertEqual(rc, 0, err)
        self.assertIn("FAST-DONE clean", out)
        self.assertIn("GITLAB:", out)
        log = subprocess.run(
            ["git", "rev-parse", "--verify", "HEAD"], cwd=self.root,
            capture_output=True, text=True)
        self.assertNotEqual(log.returncode, 0)

    def test_a_dirty_path_with_no_check_commits_nothing(self):
        self.change()
        rc, out, err = self._done(["app.py"], check=None)
        self.assertEqual(rc, 2, err or out)
        self.assertIn("FAIL check - files changed and no --check was given", out)
        self.assertEqual(self.next_lines(out), [
            "NEXT: pass --check <the command that proves the change works for "
            "real: the test command, and the app, CLI or page when the change "
            "has one> and run fast-done again. Do not push."], out)
        self.assertTrue(self.no_head(), out)
        self.assertEqual(self.staged("app.py"), [])

    def test_a_failing_check_leaves_the_named_file_unstaged(self):
        self.change()
        rc, out, err = self._done(
            ["app.py"], check="echo 'FAILED (failures=1)' >&2; exit 1")
        self.assertEqual(rc, 1, err or out)
        self.assertIn("FAIL check - exit 1", out)
        self.assertIn("  FAILED (failures=1)", out)
        self.assertEqual(self.next_lines(out), [
            "NEXT: fix every failure and run fast-done again. "
            "Nothing was committed. Do not push."], out)
        self.assertNotIn("FAST-DONE committed", out)
        self.assertTrue(self.no_head(), out)
        self.assertEqual(self.staged("app.py"), [])
        self.assertEqual(self.git("status", "--porcelain").stdout.strip(), "?? app.py")

    def test_a_check_that_cannot_run_commits_nothing(self):
        self.change()
        rc, out, err = self._done(["app.py"], check="no-such-command-zz-9")
        self.assertEqual(rc, 1, err or out)
        self.assertIn("FAIL check - exit 127", out)
        self.assertIn("Nothing was committed", out)
        self.assertTrue(self.no_head(), out)
        self.assertEqual(self.staged("app.py"), [])

    def test_the_check_runs_from_the_repository_root(self):
        # The caller may sit in a sub-folder; the check still sees the repo root
        # as its working directory, like the git calls do.
        self.change()
        os.makedirs(os.path.join(self.root, "pkg"))
        rc, out, err = run_at_cwd(
            ["fast-done", "--check", "test -f app.py",
             "--message-file", self.msg, "--gitlab-file", self.note,
             "--", "app.py"],
            os.path.join(self.root, "pkg"))
        self.assertEqual(rc, 0, err or out)
        self.assertIn("FAST-DONE committed", out)
        self.assertNotIn("FAIL check", out)

    def test_clean_and_already_committed_need_no_check(self):
        rc, out, err = self._done([], check=None)
        self.assertEqual(rc, 0, err or out)
        self.assertIn("FAST-DONE clean", out)
        self.change()
        self.assertEqual(self._done(["app.py"])[0], 0)
        rc, out, err = self._done(["app.py"], check=None)
        self.assertEqual(rc, 0, err or out)
        self.assertIn("FAST-DONE already-committed", out)
        # A check that would fail proves neither ending ever runs one.
        for paths in ([], ["app.py"]):
            with self.subTest(paths=paths):
                rc, out, err = self._done(paths, check="exit 1")
                self.assertEqual(rc, 0, err or out)
                self.assertNotIn("FAIL check", out)

    def test_an_ignored_dirty_path_never_triggers_the_check(self):
        with open(os.path.join(self.root, ".gitignore"), "w", encoding="utf-8") as fh:
            fh.write("cache.log\n")
        self.change("cache.log", "scratch\n")
        rc, out, err = self._done(["cache.log"], check="exit 1")
        self.assertEqual(rc, 0, err or out)
        self.assertNotIn("FAIL check", out)
        self.assertTrue(self.no_head(), out)
        self.assertEqual(self.staged("cache.log"), [])

    def test_a_trailer_in_the_message_fails_before_the_check_runs(self):
        with open(self.msg, "w", encoding="utf-8") as fh:
            fh.write("Add the login retry limit\n\nCo-authored-by: Bot <b@b>\n")
        self.change()
        rc, out, err = self._done(["app.py"], check="exit 1")
        self.assertEqual(rc, 2, err or out)
        self.assertIn("FAIL message: trailer is not allowed", out)
        self.assertNotIn("FAIL check", out)
        self.assertTrue(self.no_head(), out)
        self.assertEqual(self.staged("app.py"), [])


class ShipLineTests(unittest.TestCase):
    """The binding FAST and SLOW endings name the real check."""

    def test_ship_names_the_check_and_says_written_code_is_not_done(self):
        self.assertEqual(
            handoff._ship("After the real check passes, and not before"),
            " After the real check passes, and not before, run this handoff.py "
            "fast-done --check <the command that proves the change works for "
            "real: the test command, and the app, CLI or page when the change "
            "has one> --message-file <msg> --gitlab-file <note> -- <paths this "
            "task changed>. fast-done runs the check and commits nothing when it "
            "does not pass. Written code is not done until that check passed in "
            "this session. One that fails or cannot run means NOT DONE: fix it, "
            "or stop and say so on the first line; never commit it or call it "
            "done. Both files are English. Show COMMIT and GITLAB in the chat. "
            "Do not push. Do not commit any other path.")

    def test_slow_ship_prints_the_same_check_and_not_done(self):
        line = handoff._slow_ship("After that review is clean, and not before")
        self.assertIn(
            " --check <the command that proves the change works for real: the "
            "test command, and the app, CLI or page when the change has one>, "
            "--message-file <msg> and --gitlab-file <note> when the task "
            "changed files -- <paths this task changed>. slow-done runs the "
            "check, files the summary under .done-slow and commits those "
            "paths with it. Written code is not done until that check "
            "passed in this session.", line)
        self.assertIn("never commit it or call it done. Both note files are English. "
                      "Show SUMMARY, COMMIT and GITLAB in the chat.", line)
        self.assertNotIn("<the test command>", line)
        # A task that only reads has no check to name and nothing to commit.
        read_only = handoff._slow_ship("After the answer is written", check=False)
        self.assertNotIn("--check", read_only)
        self.assertNotIn("Written code is not done", read_only)
        self.assertIn("commits nothing", read_only)

    def test_only_the_three_test_worded_ship_callers_take_the_new_when(self):
        source = inspect.getsource(handoff._prelude)
        new = '_ship("After the real check passes, and not before")'
        self.assertEqual(source.count(new), 3)
        self.assertNotIn("After that test passes", source)
        self.assertNotIn("After those tests pass", source)
        for kept in ("after check passes, and not before",
                     "After devteam finish succeeds, and not before",
                     "After close names the root cause and the fix test passes, and not before",
                     "After finalize succeeds, and not before",
                     "After that finish bash passes, and not before"):
            self.assertIn(kept, source)


SUMMARY = (
    "# SLOW summary: add the retry limit\n\n"
    "| # | Idea | What was done | What verified it |\n"
    "| --- | --- | --- | --- |\n"
    "| 1 | Cap retries at three | app.py plus a test | suite green |\n\n"
    "Leftovers: none\n"
    "Rollback: git revert HEAD\n")


class SlowDoneTests(unittest.TestCase):
    """slow-done: the check, the summary under .done-slow, the commit with it."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        for key, value in (
                ("user.email", "t@t"), ("user.name", "t"),
                ("commit.gpgsign", "false")):
            subprocess.run(
                ["git", "config", key, value], cwd=self.root, check=True)
        self.msg, self.note = _note_files()
        self.addCleanup(os.remove, self.msg)
        self.addCleanup(os.remove, self.note)
        self.summary = os.path.join(self.root, "summary.md")

    def write_summary(self, text=SUMMARY):
        with open(self.summary, "w", encoding="utf-8") as fh:
            fh.write(text)

    def change(self, name="app.py", body="print('hi')\n"):
        with open(os.path.join(self.root, name), "w", encoding="utf-8") as fh:
            fh.write(body)

    def done(self, paths, check=None, notes=True):
        args = ["slow-done", "--summary-file", self.summary]
        if check is not None:
            args += ["--check", check]
        if notes:
            args += ["--message-file", self.msg, "--gitlab-file", self.note]
        return run_at_cwd(args + ["--"] + paths, self.root)

    def filed(self):
        folder = os.path.join(self.root, ".done-slow")
        return sorted(os.listdir(folder)) if os.path.isdir(folder) else []

    def git(self, *args):
        return subprocess.run(["git"] + list(args), cwd=self.root,
                              capture_output=True, text=True)

    def test_commits_the_dirty_paths_with_the_summary(self):
        self.write_summary()
        self.change()
        self.change("notes.txt", "scratch\n")
        rc, out, err = self.done(["app.py"], check="true")
        self.assertEqual(rc, 0, err or out)
        self.assertIn("SLOW-DONE committed", out)
        self.assertIn("SUMMARY .done-slow/", out)
        self.assertIn("Do not push", out)
        filed = self.filed()
        self.assertEqual(len(filed), 1, out)
        self.assertRegex(
            filed[0],
            r"^\d{4}-\d{2}-\d{2}-\d{4}-slow-summary-add-the-retry-limit\.md$")
        self.assertFalse(os.path.exists(self.summary))
        tracked = self.git("show", "--name-only", "--format=", "HEAD").stdout.split()
        self.assertEqual(sorted(tracked), [".done-slow/" + filed[0], "app.py"])
        self.assertEqual(self.git("log", "-1", "--format=%s").stdout.strip(),
                         "Add the login retry limit")
        self.assertEqual(self.git("status", "--porcelain").stdout.strip(),
                         "?? notes.txt")

    def test_a_vietnamese_summary_files_and_slugs_without_marks(self):
        # .done-slow summaries are Vietnamese: tone marks pass the gate and the
        # filed name stays ASCII ("đăng nhập" keeps its d).
        vietnamese = (
            "# Tóm tắt SLOW: thêm giới hạn thử đăng nhập\n\n"
            "| # | Ý tưởng | Đã làm gì | Cái gì xác nhận |\n"
            "| --- | --- | --- | --- |\n"
            "| 1 | Giới hạn số lần thử đăng nhập | app.py kèm một test | bộ test xanh |\n\n"
            "Leftovers: không còn\n"
            "Rollback: git revert HEAD\n")
        self.write_summary(vietnamese)
        self.change()
        rc, out, err = self.done(["app.py"], check="true")
        self.assertEqual(rc, 0, err or out)
        self.assertIn("SUMMARY .done-slow/", out)
        filed = self.filed()
        self.assertEqual(len(filed), 1, out)
        self.assertRegex(
            filed[0],
            r"^\d{4}-\d{2}-\d{2}-\d{4}-tom-tat-slow-them-gioi-han-thu-dang-nhap\.md$")

    def test_a_changed_file_needs_a_check(self):
        self.write_summary()
        self.change()
        rc, out, err = self.done(["app.py"])
        self.assertEqual(rc, 2, err or out)
        self.assertIn("FAIL check - files changed and no --check was given", out)
        self.assertEqual(self.filed(), [])

    def test_a_failing_check_files_and_commits_nothing(self):
        self.write_summary()
        self.change()
        rc, out, err = self.done(
            ["app.py"], check="echo 'FAILED (failures=1)' >&2; exit 1")
        self.assertEqual(rc, 1, err or out)
        self.assertIn("FAIL check - exit 1", out)
        self.assertIn("FAILED (failures=1)", out)
        self.assertIn("Nothing was filed or committed", out)
        self.assertEqual(self.filed(), [])
        self.assertTrue(os.path.exists(self.summary))
        self.assertNotEqual(self.git("rev-parse", "--verify", "HEAD").returncode, 0)

    def test_an_invalid_summary_is_not_filed(self):
        data_row = "| 1 | Cap retries at three | app.py plus a test | suite green |\n"
        cases = (
            ("no table", SUMMARY.replace("|", "/"), "no markdown table"),
            ("header only", SUMMARY.replace(data_row, ""), "no markdown table"),
            ("no leftovers", SUMMARY.replace("Leftovers: none\n", ""),
             "no 'Leftovers:' line"),
            ("no rollback", SUMMARY.replace("Rollback: git revert HEAD\n", ""),
             "no 'Rollback:' line"),
            ("empty label", SUMMARY.replace("Leftovers: none", "Leftovers:"),
             "no 'Leftovers:' line"),
        )
        for name, text, problem in cases:
            with self.subTest(name=name):
                self.write_summary(text)
                rc, out, err = self.done(["app.py"], check="true")
                self.assertEqual(rc, 2, err or out)
                self.assertIn("FAIL summary - " + problem, out)
                self.assertEqual(self.filed(), [])

    def test_a_read_only_run_files_the_summary_and_commits_nothing(self):
        self.write_summary()
        rc, out, err = self.done([], notes=False)
        self.assertEqual(rc, 0, err or out)
        self.assertIn("SLOW-DONE clean", out)
        self.assertEqual(len(self.filed()), 1, out)
        self.assertNotEqual(self.git("rev-parse", "--verify", "HEAD").returncode, 0)

    def test_a_name_collision_gets_a_numbered_name(self):
        for _ in range(2):
            self.write_summary()
            self.assertEqual(self.done([], notes=False)[0], 0)
        filed = self.filed()
        self.assertEqual(len(filed), 2, filed)
        self.assertTrue(any(name.endswith("-2.md") for name in filed), filed)

    def test_an_unsafe_path_is_refused_before_anything_is_filed(self):
        self.write_summary()
        rc, out, err = self.done(["../outside.py"], check="true")
        self.assertEqual(rc, 2, err or out)
        self.assertIn("FAIL path: ../outside.py", out)
        self.assertEqual(self.filed(), [])

    def test_a_named_folder_covers_the_dirty_files_under_it(self):
        # Review finding (2026-11-27): a folder is a natural answer to "paths
        # this task changed"; it must not read as "nothing changed".
        self.write_summary()
        os.makedirs(os.path.join(self.root, "pkg"))
        self.change(os.path.join("pkg", "mod.py"))
        rc, out, err = self.done(["pkg"])
        self.assertEqual(rc, 2, err or out)
        self.assertIn("FAIL check - files changed and no --check was given", out)
        self.assertEqual(self.filed(), [])
        rc, out, err = self.done(["pkg"], check="true")
        self.assertEqual(rc, 0, err or out)
        self.assertIn("SLOW-DONE committed", out)
        tracked = self.git("show", "--name-only", "--format=", "HEAD").stdout.split()
        self.assertEqual(sorted(tracked),
                         sorted([".done-slow/" + self.filed()[0], "pkg/mod.py"]))

    def test_a_file_with_a_non_ascii_name_is_seen_as_changed(self):
        self.write_summary()
        name = "th\u1ee3c.py"
        self.change(name)
        rc, out, err = self.done([name])
        self.assertEqual(rc, 2, err or out)
        self.assertIn("FAIL check - files changed and no --check was given", out)
        self.assertEqual(self.filed(), [])
        rc, out, err = self.done([name], check="true")
        self.assertEqual(rc, 0, err or out)
        tracked = self.git("-c", "core.quotepath=off", "show", "--name-only",
                           "--format=", "HEAD").stdout.split()
        self.assertEqual(sorted(tracked), sorted([".done-slow/" + self.filed()[0], name]))

    def test_a_folder_that_is_not_a_repository_files_the_summary_and_commits_nothing(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        summary = os.path.join(root, "summary.md")
        with open(summary, "w", encoding="utf-8") as fh:
            fh.write(SUMMARY)
        rc, out, err = run_at_cwd(["slow-done", "--summary-file", summary], root)
        self.assertEqual(rc, 0, err or out)
        self.assertIn("SUMMARY .done-slow/", out)
        self.assertIn("SLOW-DONE clean", out)
        self.assertEqual(len(os.listdir(os.path.join(root, ".done-slow"))), 1, out)
        self.assertFalse(os.path.exists(os.path.join(root, ".git")))

    def test_missing_notes_fail_before_anything_is_filed(self):
        self.write_summary()
        self.change()
        rc, out, err = self.done(["app.py"], check="true", notes=False)
        self.assertEqual(rc, 2, err or out)
        self.assertIn("FAIL message: missing path", out)
        self.assertEqual(self.filed(), [])

    def test_a_named_path_that_is_not_in_the_repo_fails_before_filing(self):
        self.write_summary()
        self.change()
        rc, out, err = self.done(["app.py", "nope.py"], check="true")
        self.assertEqual(rc, 2, err or out)
        self.assertIn("FAIL path: nope.py", out)
        self.assertEqual(self.filed(), [])

    def test_a_summary_that_is_not_utf_8_is_refused(self):
        with open(self.summary, "wb") as fh:
            fh.write(b"# SLOW summary: \xff\xfe\n")
        rc, out, err = self.done([], notes=False)
        self.assertEqual(rc, 2, err or out)
        self.assertIn("FAIL summary: cannot read it", out)
        self.assertEqual(self.filed(), [])

    def test_two_table_headers_with_no_data_row_are_refused(self):
        header = "| # | Idea | What was done | What verified it |\n| --- | --- | --- | --- |\n"
        text = ("# SLOW summary: add the retry limit\n\n" + header + "\n" + header +
                "\nLeftovers: none\nRollback: git revert HEAD\n")
        self.write_summary(text)
        rc, out, err = self.done([], notes=False)
        self.assertEqual(rc, 2, err or out)
        self.assertIn("FAIL summary - no markdown table", out)
        self.assertEqual(self.filed(), [])

    def test_code_the_engine_already_committed_gets_the_summary_as_its_own_commit(self):
        # A z-dev-team run merges its slices itself, so slow-done finds the
        # named paths clean. The summary still lands in git, on its own.
        self.write_summary()
        self.change()
        subprocess.run(["git", "add", "app.py"], cwd=self.root, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "slice one"], cwd=self.root, check=True)
        engine_commit = self.git("rev-parse", "HEAD").stdout
        rc, out, err = self.done(["app.py"])
        self.assertEqual(rc, 0, err or out)
        self.assertIn("SLOW-DONE committed", out)
        self.assertIn("ALREADY app.py", out)
        self.assertNotIn("SLOW-DONE clean", out)
        self.assertEqual(self.git("rev-parse", "HEAD~1").stdout, engine_commit)
        tracked = self.git("show", "--name-only", "--format=", "HEAD").stdout.split()
        self.assertEqual(tracked, [".done-slow/" + self.filed()[0]])

    def done_at(self, summary, paths, check=None):
        args = ["slow-done", "--summary-file", summary, "--message-file", self.msg,
                "--gitlab-file", self.note]
        if check is not None:
            args += ["--check", check]
        return run_at_cwd(args + ["--"] + paths, self.root)

    def test_a_summary_inside_a_named_folder_is_not_a_changed_file(self):
        # Review finding (2026-11-27): the summary used to be moved away first and
        # then reported as a path "not in this repo", after it was already filed.
        os.makedirs(os.path.join(self.root, "docs"))
        summary = os.path.join("docs", "summary.md")
        with open(os.path.join(self.root, summary), "w", encoding="utf-8") as fh:
            fh.write(SUMMARY)
        self.change()
        self.change(os.path.join("docs", "guide.md"), "guide\n")
        rc, out, err = self.done_at(summary, ["app.py", "docs"], check="true")
        self.assertEqual(rc, 0, err or out)
        self.assertIn("SLOW-DONE committed", out)
        self.assertEqual(len(self.filed()), 1, out)
        tracked = sorted(self.git("show", "--name-only", "--format=", "HEAD").stdout.split())
        self.assertEqual(tracked, sorted([".done-slow/" + self.filed()[0], "app.py",
                                          "docs/guide.md"]))

    def test_a_secret_under_a_named_folder_stops_before_anything_is_filed(self):
        self.write_summary()
        os.makedirs(os.path.join(self.root, "config"))
        self.change(os.path.join("config", "credentials"), "token=1\n")
        rc, out, err = self.done(["config"], check="true")
        self.assertEqual(rc, 2, err or out)
        self.assertIn("FAIL secret: config/credentials", out)
        self.assertEqual(self.filed(), [])
        self.assertTrue(os.path.exists(self.summary))
        self.assertNotEqual(self.git("rev-parse", "--verify", "HEAD").returncode, 0)

    def test_a_summary_written_over_a_tracked_file_is_refused_and_left_in_place(self):
        os.makedirs(os.path.join(self.root, "docs"))
        readme = os.path.join(self.root, "docs", "README.md")
        with open(readme, "w", encoding="utf-8") as fh:
            fh.write("guide\n")
        subprocess.run(["git", "add", "."], cwd=self.root, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "docs"], cwd=self.root, check=True)
        with open(readme, "w", encoding="utf-8") as fh:
            fh.write(SUMMARY)
        before = self.git("rev-parse", "HEAD").stdout
        rc, out, err = self.done_at(os.path.join("docs", "README.md"), ["docs"], check="true")
        self.assertEqual(rc, 2, err or out)
        self.assertIn("FAIL summary: docs/README.md is a tracked file", out)
        self.assertTrue(os.path.exists(readme))
        self.assertEqual(self.filed(), [])
        self.assertEqual(self.git("rev-parse", "HEAD").stdout, before)
        self.assertEqual(self.git("status", "--porcelain").stdout.rstrip("\n"),
                         " M docs/README.md")

    def test_rerunning_with_the_filed_summary_files_no_second_copy(self):
        self.write_summary()
        self.change()
        self.assertEqual(self.done(["app.py"], check="true")[0], 0)
        filed = self.filed()
        self.assertEqual(len(filed), 1, filed)
        rc, out, err = self.done_at(os.path.join(self.root, ".done-slow", filed[0]), ["app.py"])
        self.assertEqual(rc, 0, err or out)
        self.assertEqual(self.filed(), filed)
        self.assertIn("SLOW-DONE already-committed", out)

    def test_a_named_path_the_check_removes_fails_before_filing(self):
        # The paths are read again after the check, so a vanished one is judged
        # before the summary is filed, not after.
        self.write_summary()
        self.change("extra.txt", "scratch\n")
        rc, out, err = self.done(["extra.txt"], check="rm extra.txt")
        self.assertEqual(rc, 2, err or out)
        self.assertIn("FAIL path: extra.txt", out)
        self.assertEqual(self.filed(), [])
        self.assertTrue(os.path.exists(self.summary))

    def test_the_missing_check_next_line_names_the_real_check(self):
        self.write_summary()
        self.change()
        rc, out, err = self.done(["app.py"])
        self.assertEqual(rc, 2, err or out)
        self.assertIn("FAIL check - files changed and no --check was given", out)
        nxt = [line for line in out.splitlines() if line.startswith("NEXT:")]
        self.assertEqual(nxt, ["NEXT: pass --check <the command that proves the "
                               "change works for real: the test command, and the "
                               "app, CLI or page when the change has one> and run "
                               "slow-done again. Do not push."], out)
        self.assertIn("the command that proves the change works for real", nxt[0])
        self.assertEqual(self.filed(), [])
        self.assertNotEqual(self.git("rev-parse", "--verify", "HEAD").returncode, 0)
        rc, out, err = self.done(["app.py"], check="exit 1")
        self.assertEqual(rc, 1, err or out)
        self.assertIn("FAIL check - exit 1", out)
        self.assertIn("Nothing was filed or committed", out)
        self.assertEqual(self.filed(), [])
        rc, out, err = self.done(["app.py"], check="true")
        self.assertEqual(rc, 0, err or out)
        self.assertIn("SLOW-DONE committed", out)

    def test_the_check_runs_once_before_the_summary_is_filed(self):
        # The gate runs before anything is filed; the commit code it calls after
        # that is slow-done's own, so the check does not run a second time.
        self.write_summary()
        self.change()
        rc, out, err = self.done(
            ["app.py"], check="test ! -d .done-slow && echo run >> check.log")
        self.assertEqual(rc, 0, err or out)
        self.assertIn("SLOW-DONE committed", out)
        with open(os.path.join(self.root, "check.log"), encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "run\n")


def run_at_cwd(args, cwd):
    proc = subprocess.run(
        [sys.executable, HANDOFF] + args,
        capture_output=True, text=True, timeout=60, cwd=cwd)
    return proc.returncode, proc.stdout, proc.stderr


class SpecLintTests(unittest.TestCase):
    def write(self, text):
        fh = tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8")
        fh.write(textwrap.dedent(text))
        fh.close()
        self.addCleanup(os.remove, fh.name)
        return fh.name

    def lint(self, path):
        proc = subprocess.run(
            [sys.executable, CHECK_SPEC, path],
            capture_output=True, text=True, timeout=30)
        return proc.returncode, proc.stdout

    def test_sourced_price_passes(self):
        path = self.write("""
            Verdict: BUILD WITH CHANGES
            Competitors charge $19/mo - https://example.com/pricing (2026-10-01)
        """)
        rc, out = self.lint(path)
        self.assertEqual(rc, 0, out)

    def test_bare_price_fails(self):
        path = self.write("""
            Verdict: BUILD
            The market is $4 billion and growing 20% a year.
        """)
        rc, out = self.lint(path)
        self.assertEqual(rc, 1)
        self.assertIn("FAIL money", out)

    def test_labeled_estimate_passes(self):
        path = self.write("""
            DON'T BUILD AS-IS
            Revenue year one is $50k ESTIMATE (10 customers x $400).
        """)
        rc, out = self.lint(path)
        self.assertEqual(rc, 0, out)

    def test_missing_verdict_fails(self):
        path = self.write("A note with no decision.\n")
        rc, out = self.lint(path)
        self.assertEqual(rc, 1)
        self.assertIn("FAIL verdict", out)


NEW_SIBLINGS = (
    "z-find-skills",
    "z-ui-frontend-design",
    "z-ui-ux-pro-max",
    "z-game-dev-router",
    "z-video-shotcraft",
    "z-viral-video-studio",
)


class SiblingRouteTests(unittest.TestCase):
    """Every installed z-* sibling is a route, call, and exit target."""

    def test_skills_lists_all_fourteen_folders(self):
        self.assertEqual(len(handoff.SKILLS), 14)
        for name in NEW_SIBLINGS:
            self.assertIn(name, handoff.SKILLS)

    def test_route_rules_sit_between_docs_and_diff_summary(self):
        names = [name for name, _rx in handoff.ROUTE_RULES]
        self.assertEqual(len(names), 13)
        docs_pos = names.index("z-doc-generator")
        self.assertEqual(names[docs_pos + 1:docs_pos + 7], list(NEW_SIBLINGS))
        self.assertEqual(names[docs_pos + 7], "z-git-diff-summary")

    def test_find_a_skill_requests_route_to_find_skills(self):
        for text in ("find a skill for image search",
                     "install a skill for pdf",
                     "them skill cho x",
                     "add a skill for pdf"):
            with self.subTest(text=text):
                _rc, out = run(["route", "--self", "z-brainstorming"], text)
                self.assertIn("HANDOFF z-find-skills", out)

    def test_ui_design_requests_route_to_frontend_design(self):
        for text in ("make the ui look distinctive", "visual design pass",
                     "thiet ke giao dien"):
            with self.subTest(text=text):
                _rc, out = run(["route", "--self", "z-brainstorming"], text)
                self.assertIn("HANDOFF z-ui-frontend-design", out)

    def test_ui_ux_system_requests_route_to_ui_ux_pro_max(self):
        for text in ("set up a design system for the dashboard",
                     "ux audit of the checkout flow",
                     "pick the typography and color palette",
                     "review the accessibility of the settings page",
                     "he thong thiet ke cho dashboard"):
            with self.subTest(text=text):
                _rc, out = run(["route", "--self", "z-brainstorming"], text)
                self.assertIn("HANDOFF z-ui-ux-pro-max", out)

    def test_frontend_design_still_wins_for_its_own_phrases(self):
        # z-ui-frontend-design sits before z-ui-ux-pro-max in the rule table.
        for text in ("make the ui look distinctive", "visual design pass",
                     "thiet ke giao dien"):
            _rc, out = run(["route", "--self", "z-brainstorming"], text)
            self.assertIn("HANDOFF z-ui-frontend-design", out)

    def test_vietnamese_diacritics_fold_before_matching(self):
        cases = (
            ("thi\u1ebft k\u1ebf giao di\u1ec7n", "z-ui-frontend-design"),
            ("l\u00e0m game", "z-game-dev-router"),
            ("t\u00ecm skill", "z-find-skills"),
        )
        for text, target in cases:
            with self.subTest(text=text):
                _rc, out = run(["route", "--self", "z-brainstorming"], text)
                self.assertIn("HANDOFF %s" % target, out)

    def test_game_requests_route_to_gamedev(self):
        for text in ("make a platformer game", "lam game",
                     "add a shader to the player"):
            with self.subTest(text=text):
                _rc, out = run(["route", "--self", "z-brainstorming"], text)
                self.assertIn("HANDOFF z-game-dev-router", out)

    def test_product_video_requests_route_to_shotcraft(self):
        for text in ("create a product promo video",
                     "build the promo in remotion"):
            with self.subTest(text=text):
                _rc, out = run(["route", "--self", "z-brainstorming"], text)
                self.assertIn("HANDOFF z-video-shotcraft", out)

    def test_viral_video_requests_route_to_viral_studio(self):
        for text in ("plan a tiktok short", "viral video script"):
            with self.subTest(text=text):
                _rc, out = run(["route", "--self", "z-brainstorming"], text)
                self.assertIn("HANDOFF z-viral-video-studio", out)

    def test_a_feature_without_a_domain_word_stays(self):
        _rc, out = run(["route", "--self", "z-brainstorming"], "add dark mode")
        self.assertIn("STAY z-brainstorming", out)

    def test_a_game_bug_report_still_routes_to_debugging(self):
        # z-systematic-debugging sits earlier in the rule table, so its match
        # wins over the game-domain words.
        _rc, out = run(["route", "--self", "z-brainstorming"],
                       "game crashes with traceback")
        self.assertIn("HANDOFF z-systematic-debugging", out)

    def test_two_domains_pick_the_higher_priority_rule(self):
        # z-video-shotcraft is inserted before z-viral-video-studio, so a
        # request naming both domains resolves deterministically.
        _rc, out = run(["route", "--self", "z-brainstorming"],
                       "promo video for a tiktok short")
        self.assertIn("HANDOFF z-video-shotcraft", out)

    def test_because_reasons_and_unchanged_suppress_sets(self):
        probes = {
            "z-find-skills": ("find a skill for image search",
                              "the request asks to find or install a skill"),
            "z-ui-frontend-design": ("visual design pass",
                                  "the request is a UI or visual design change"),
            "z-ui-ux-pro-max": ("set up a design system for the dashboard",
                                "the request is UI/UX system work: design systems, "
                                "typography, accessibility, or ux review"),
            "z-game-dev-router": ("lam game",
                                  "the request is game development work"),
            "z-video-shotcraft": ("create a product promo video",
                                  "the request is a product promo video"),
            "z-viral-video-studio": ("plan a tiktok short",
                                     "the request is a viral short video"),
        }
        for name, (request, why) in probes.items():
            self.assertIn(name, handoff.BECAUSE)
            _rc, out = run(["route", "--self", "z-brainstorming"], request)
            self.assertIn("BECAUSE: %s" % why, out)
        self.assertEqual(handoff.SUPPRESS_IF_FEATURE,
                         {"z-doc-generator", "z-git-diff-summary"})
        self.assertEqual(handoff.FEATURE_BOUNCE, {
            "z-doc-generator", "z-git-diff-summary",
            "z-requirements-code-audit", "z-systematic-debugging"})

    def test_brainstorming_gained_the_six_exit_events(self):
        expected = (
            ("find-skill", "z-find-skills"),
            ("ui-design", "z-ui-frontend-design"),
            ("ui-ux", "z-ui-ux-pro-max"),
            ("game-dev", "z-game-dev-router"),
            ("product-video", "z-video-shotcraft"),
            ("viral-video", "z-viral-video-studio"),
        )
        exits = dict((event, target)
                     for event, target, _why in handoff.EXITS["z-brainstorming"])
        for event, target in expected:
            self.assertEqual(exits.get(event), target)
            rc, out = run(["next", "--self", "z-brainstorming", "--event", event])
            self.assertEqual(rc, 0)
            self.assertIn("HANDOFF %s" % target, out)
            self.assertIn("RESULT next action=handoff name=%s" % target, out)

    def test_each_new_skill_exits_by_design_implement_and_bug(self):
        targets = {"design": "z-brainstorming", "implement": "z-dev-team",
                   "bug": "z-systematic-debugging"}
        for name in NEW_SIBLINGS:
            exits = dict((event, target)
                         for event, target, _why in handoff.EXITS.get(name, ()))
            self.assertEqual(exits, targets, name)
            line = handoff.exits_line(name)
            for event, target in sorted(exits.items()):
                self.assertIn("%s=%s" % (event, target), line, name)
        rc, out = run(["next", "--self", "z-game-dev-router", "--event", "implement"])
        self.assertEqual(rc, 0)
        self.assertIn("HANDOFF z-dev-team", out)
        self.assertIn("RESULT next action=handoff name=z-dev-team", out)
        _rc, out = run(["next", "--self", "z-video-shotcraft", "--event", "design"])
        self.assertIn("HANDOFF z-brainstorming", out)
        _rc, out = run(["next", "--self", "z-viral-video-studio", "--event", "bug"])
        self.assertIn("HANDOFF z-systematic-debugging", out)

    def test_vendored_copies_are_byte_identical_after_sh_sync_sh(self):
        # The slice runs `sh _shared/sync.sh` from z-skills/; the 8 vendored
        # handoff.py copies must stay byte-identical to _shared/handoff.py.
        root = os.path.join(HERE, "..", "..")
        proc = subprocess.run(
            "sh _shared/sync.sh", shell=True, cwd=root,
            capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        with open(os.path.join(HERE, "..", "handoff.py"), "rb") as fh:
            body = fh.read()
        for name in ("z-brainstorming", "z-dev-team", "z-doc-generator",
                     "z-git-diff-summary", "z-idea-to-spec",
                     "z-requirements-code-audit", "z-systematic-debugging",
                     "z-writing-plans"):
            path = os.path.join(root, name, "scripts", "handoff.py")
            with open(path, "rb") as fh:
                self.assertEqual(fh.read(), body, name)

    def test_vendored_handoff_copies_carry_the_check_gate(self):
        # The tree as it stands, with no sync.sh run first: a vendored copy left
        # behind would still commit without the check.
        with open(os.path.join(HERE, "..", "handoff.py"), "rb") as fh:
            body = fh.read()
        self.assertIn(b"def _check_gate(", body)
        for name in ("z-brainstorming", "z-dev-team", "z-doc-generator",
                     "z-git-diff-summary", "z-idea-to-spec",
                     "z-requirements-code-audit", "z-systematic-debugging",
                     "z-writing-plans"):
            with open(os.path.join(HERE, "..", "..", name, "scripts",
                                   "handoff.py"), "rb") as fh:
                self.assertEqual(fh.read(), body, name)

    def test_ring_has_thirteen_members(self):
        self.assertEqual(len(handoff.RING), 13)
        for name in NEW_SIBLINGS:
            self.assertIn(name, handoff.RING)

    def test_brainstorming_can_call_each_new_sibling(self):
        for name in NEW_SIBLINGS:
            with self.subTest(name=name):
                rc, out = run(["call", "--self", "z-brainstorming", "--to", name], "")
                self.assertEqual(rc, 0)
                self.assertIn("HANDOFF %s" % name, out)
                self.assertIn("FROM-LINE: From: z-brainstorming,%s" % name, out)

    def test_idea_to_spec_still_cannot_call_new_siblings(self):
        rc, out = run(["call", "--self", "z-idea-to-spec", "--to", "z-find-skills"])
        self.assertEqual(rc, 2)
        self.assertIn("RESULT call action=stop name=usage", out)

    def test_max_chain_stays_three_and_cycle_refusal_intact(self):
        self.assertEqual(handoff.MAX_CHAIN, 3)
        _rc, out = run(
            ["route", "--self", "z-find-skills"],
            "From: z-brainstorming,z-dev-team\nmake a platformer game")
        self.assertIn("STOP cap", out)
        _rc, out = run(
            ["call", "--self", "z-game-dev-router", "--to", "z-find-skills"],
            "From: z-find-skills\n")
        self.assertIn("STAY z-game-dev-router", out)
        self.assertIn("already in this chain", out)


if __name__ == "__main__":
    unittest.main()
