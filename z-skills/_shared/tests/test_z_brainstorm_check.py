import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
CHECK = os.path.join(HERE, "..", "..", "z-brainstorming", "scripts", "check.py")
TODAY = "2026-10-26"

sys.path.insert(0, os.path.join(os.path.dirname(HERE), "..", "_shared"))
import decide  # noqa: E402  (path set above, like test_decide.py)


def _session_id():
    for name in ("ZCODE_SESSION_ID", "CLAUDE_CODE_SESSION_ID", "CLAUDE_SESSION_ID"):
        value = (os.environ.get(name) or "").strip()
        if value:
            return value
    return ""


def _fresh(body):
    """Add the ts/session fields a fresh-format stamp or chain carries."""
    body = dict(body)
    body.setdefault("ts", int(time.time()))
    session = _session_id()
    if session:
        body.setdefault("session", session)
    return body


def run(mode_args, stdin="", cwd=None):
    r = subprocess.run([sys.executable, "-I", CHECK] + mode_args + ["--today", TODAY], input=stdin,
                       capture_output=True, text=True, cwd=cwd, timeout=30)
    return r.returncode, r.stdout


class CitesTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="bs_check_")
        os.makedirs(os.path.join(self.root, "src"))
        with open(os.path.join(self.root, "src", "app.py"), "w", encoding="utf-8") as fh:
            fh.write("import os\n\ndef connect(url):\n    return pool.get(url)\n\nclass Pool:\n    pass\n")

    def cites(self, text):
        return run(["cites", "--root", self.root], text)

    def test_real_citation_with_snippet_is_ok(self):
        rc, out = self.cites('src/app.py:4 - connect uses the pool - "return pool.get(url)"\n')
        self.assertEqual(rc, 0, out)
        self.assertIn("OK src/app.py:4", out)

    def test_snippet_within_three_lines_is_tolerated(self):
        rc, out = self.cites('src/app.py:6 - the pool class - "return pool.get(url)"\n')
        self.assertEqual(rc, 0, out)

    def test_invented_line_number_is_bad_and_points_to_the_real_line(self):
        rc, out = self.cites('src/app.py:40 - nope - "return pool.get(url)"\n')
        self.assertEqual(rc, 1)
        self.assertIn("line out of range", out)
        rc, out = self.cites('src/app.py:7 - wrong line - "import os"\n')
        self.assertEqual(rc, 1)
        self.assertIn("appears at line 1", out)

    def test_missing_file_and_escape_are_bad(self):
        rc, out = self.cites('src/ghost.py:1 - x - "y"\n../outside.py:1 - x - "y"\n')
        self.assertEqual(rc, 1)
        self.assertIn("file not found", out)
        self.assertIn("leaves the repository root", out)

    def test_citation_without_quote_is_unchecked_not_ok(self):
        rc, out = self.cites("src/app.py:3 - connect exists\n")
        self.assertEqual(rc, 0)
        self.assertIn("NOQUOTE src/app.py:3", out)
        self.assertIn("unchecked=1", out)

    def test_host_port_is_not_a_citation(self):
        rc, out = self.cites("the service listens on example.com:443 and nothing else\n")
        self.assertEqual(rc, 0)
        self.assertIn("ok=0 bad=0 unchecked=0", out)


class WebTests(unittest.TestCase):
    GOOD = ('lib X 4.2 dropped the flag - A - https://docs.example.org/x/changelog - 2026-08-01 - '
            '"The legacy flag was removed in 4.2."')

    def web(self, text):
        return run(["web"], text)

    def test_complete_tier_a_claim_is_ok(self):
        rc, out = self.web("CLAIMS:\n" + self.GOOD.replace(" - ", " — ") + "\n")
        self.assertEqual(rc, 0, out)
        self.assertIn("ok=1 weak=0 drop=0", out)

    def test_dash_variants_are_accepted(self):
        rc, out = self.web(self.GOOD + "\n")
        self.assertIn("ok=1", out)

    def test_future_missing_or_invalid_dates_are_dropped(self):
        for date in ("2027-01-01", "2026-13-40"):
            rc, out = self.web(self.GOOD.replace("2026-08-01", date) + "\n")
            self.assertEqual(rc, 1, date)
            self.assertIn("DROP", out)
        rc, out = self.web(self.GOOD.replace(" - 2026-08-01", "") + "\n")
        self.assertEqual(rc, 1)
        self.assertIn("no date", out)

    def test_http_search_page_and_unquoted_claims_are_dropped(self):
        rc, out = self.web(self.GOOD.replace("https://", "http://") + "\n")
        self.assertIn("not https", out)
        rc, out = self.web(self.GOOD.replace("https://docs.example.org/x/changelog", "https://www.google.com/search?q=x") + "\n")
        self.assertIn("search results page", out)
        rc, out = self.web(self.GOOD.replace(' - "The legacy flag was removed in 4.2."', "") + "\n")
        self.assertIn("no verbatim quote", out)

    def test_quote_over_25_words_is_dropped(self):
        long_quote = " ".join(["word"] * 26)
        rc, out = self.web(self.GOOD.replace("The legacy flag was removed in 4.2.", long_quote) + "\n")
        self.assertEqual(rc, 1)
        self.assertIn("26 words", out)

    def test_tier_c_and_stale_claims_are_weak_not_dropped(self):
        rc, out = self.web(self.GOOD.replace(" - A - ", " - C - ") + "\n")
        self.assertEqual(rc, 0)
        self.assertIn("WEAK", out)
        rc, out = self.web(self.GOOD.replace("2026-08-01", "2024-01-15") + "\n")
        self.assertEqual(rc, 0)
        self.assertIn("months old", out)

    def test_label_lines_are_not_claims(self):
        rc, out = self.web("ANSWER: use X\nCONFLICTS: none\nVERSION_NOTES: n/a\nUNVERIFIED: none\n")
        self.assertIn("ok=0 weak=0 drop=0", out)


GOOD_SPEC = """# Design

## 1. Architecture
Two services behind one gateway, reusing the existing queue.

## 2. Components
- gateway: routes requests
- worker: drains the queue

## 3. Data flow
Request enters the gateway, is queued, and the worker writes the result.

## 4. Error handling
Failed jobs retry three times, then land in a dead-letter queue.

## 5. Testing
Contract tests per component and one end-to-end test.

## 6. Evidence
- Queue retries are idempotent - [docs](https://docs.example.org/queue) (2026-07-01)
- Gateway limit is 1000 rps - [docs](https://docs.example.org/gw) (2026-06-10)

## 7. Assumptions
- Postgres like the rest of the repo.

## 8. Out of scope
No UI changes.
"""


class SpecTests(unittest.TestCase):
    def lint(self, text):
        fd, path = tempfile.mkstemp(suffix=".md")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        return run(["spec", path])

    def test_complete_spec_passes(self):
        rc, out = self.lint(GOOD_SPEC)
        self.assertEqual(rc, 0, out)
        self.assertIn("fail=0", out)

    def test_missing_and_empty_sections_fail(self):
        rc, out = self.lint(GOOD_SPEC.replace("## 8. Out of scope\nNo UI changes.\n", ""))
        self.assertEqual(rc, 1)
        self.assertIn("FAIL Out of scope - required section is missing", out)
        rc, out = self.lint(GOOD_SPEC.replace("Contract tests per component and one end-to-end test.", ""))
        self.assertIn("FAIL Testing - section is empty", out)

    def test_placeholders_fail_but_code_fences_are_ignored(self):
        rc, out = self.lint(GOOD_SPEC.replace("No UI changes.", "No UI changes. TBD for mobile."))
        self.assertEqual(rc, 1)
        self.assertIn("placeholder", out)
        fenced = GOOD_SPEC.replace("No UI changes.", "```\n# TODO in an example\n```\nNo UI changes.")
        rc, out = self.lint(fenced)
        self.assertEqual(rc, 0, out)

    def test_evidence_lines_need_https_and_a_date(self):
        rc, out = self.lint(GOOD_SPEC.replace("(2026-07-01)", ""))
        self.assertEqual(rc, 1)
        self.assertIn("no (YYYY-MM-DD) date", out)
        rc, out = self.lint(GOOD_SPEC.replace("https://docs.example.org/queue", "docs.example.org/queue"))
        self.assertIn("no https URL", out)

    def test_repo_internal_design_may_say_none(self):
        text = GOOD_SPEC.split("## 6. Evidence")[0] + "## 6. Evidence\nNone: repo-internal change.\n\n## 7. Assumptions\n- Same DB.\n\n## 8. Out of scope\nNo UI work planned.\n"
        rc, out = self.lint(text)
        self.assertEqual(rc, 0, out)

    def test_a_bare_none_or_na_evidence_is_not_called_empty(self):
        for body in ("none", "n/a", "None"):
            with self.subTest(body=body):
                text = GOOD_SPEC.split("## 6. Evidence")[0] + (
                    "## 6. Evidence\n%s\n\n## 7. Assumptions\n- Same DB.\n\n"
                    "## 8. Out of scope\nNo UI work planned.\n" % body)
                rc, out = self.lint(text)
                self.assertEqual(rc, 0, out)
                self.assertNotIn("section is empty", out)

    def test_a_blank_evidence_section_is_still_empty(self):
        text = GOOD_SPEC.split("## 6. Evidence")[0] + (
            "## 6. Evidence\n\n## 7. Assumptions\n- Same DB.\n\n"
            "## 8. Out of scope\nNo UI work planned.\n")
        rc, out = self.lint(text)
        self.assertEqual(rc, 1)
        self.assertIn("FAIL Evidence - section is empty", out)


class SpecChainTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="bs_chain_")
        fd, self.path = tempfile.mkstemp(suffix=".md")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(GOOD_SPEC)

    def chain(self, body):
        os.makedirs(os.path.join(self.root, ".brainstorm", "drafts"))
        with open(os.path.join(self.root, ".brainstorm", "drafts", "chain.json"),
                  "w", encoding="utf-8") as fh:
            json.dump(_fresh(body), fh)

    def test_a_passing_spec_on_a_fast_chain_prints_the_handoff(self):
        self.chain({"mode": "fast", "continue": True})
        rc, out = run(["spec", self.path], cwd=self.root)
        self.assertEqual(rc, 0, out)
        self.assertIn("RESULT spec fail=0", out)
        self.assertIn("HANDOFF z-writing-plans", out)
        self.assertIn("NEXT-EXTRA:", out)
        self.assertIn("--self z-writing-plans", out)
        self.assertLess(out.index("RESULT spec"), out.index("HANDOFF"))

    def test_a_failing_spec_prints_no_handoff(self):
        self.chain({"mode": "fast", "continue": True})
        fd, path = tempfile.mkstemp(suffix=".md")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(GOOD_SPEC.replace("## 8. Out of scope\nNo UI changes.\n", ""))
        rc, out = run(["spec", path], cwd=self.root)
        self.assertEqual(rc, 1)
        self.assertNotIn("HANDOFF", out)

    def test_a_passing_spec_without_a_chain_prints_no_handoff(self):
        rc, out = run(["spec", self.path], cwd=self.root)
        self.assertEqual(rc, 0)
        self.assertNotIn("HANDOFF", out)

    def test_a_slow_chain_prints_no_handoff(self):
        self.chain({"mode": "slow", "continue": True})
        rc, out = run(["spec", self.path], cwd=self.root)
        self.assertEqual(rc, 0)
        self.assertNotIn("HANDOFF", out)


class SendTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="bs_send_")
        os.makedirs(os.path.join(self.root, "src"))
        with open(os.path.join(self.root, "src", "app.py"), "w", encoding="utf-8") as fh:
            fh.write("import os\n\ndef connect(url):\n    return pool.get(url)\n")

    def ledger(self, facts=None):
        path = os.path.join(self.root, "ledger.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"facts": facts or []}, fh)
        return path

    def send(self, text, extra=None, ledger=False):
        args = ["send", "--root", self.root] + (extra or [])
        if ledger:
            args += ["--ledger", self.ledger() if ledger is True else ledger]
        return run(args, text)

    def test_bounded_design_passes(self):
        text = (
            "Path: Bounded - add a flag on the existing export.\n"
            "Out of scope: no new format.\n"
            "Assumptions: CSV stays the default.\n"
            "Evidence: repo-internal.\n"
            "Approve this design?\n"
            "- Keep CSV as the default?\n"
        )
        rc, out = self.send(text, ledger=True)
        self.assertEqual(rc, 0, out)
        self.assertIn("fail=0", out)

    def test_missing_path_line_fails(self):
        rc, out = self.send("Here is the design.\nApprove this design?\n")
        self.assertEqual(rc, 1)
        self.assertIn("FAIL path", out)

    def test_too_many_questions_fail(self):
        text = (
            "Path: Bounded - add a flag.\n"
            "Out of scope: none.\n"
            "Assumptions: one caller.\n"
            "Approve this design?\n"
            "Which store? Which queue? Which region? Which key? Which ttl?\n"
        )
        rc, out = self.send(text)
        self.assertEqual(rc, 1)
        self.assertIn("FAIL questions", out)

    def test_architectural_needs_two_approaches(self):
        thin = (
            "Path: Architectural - new billing subsystem.\n"
            "APPROACH 1: extend invoices\n"
            "Out of scope: no tax filing.\n"
            "Assumptions: one currency.\n"
            "Approve this design?\n"
        )
        rc, out = self.send(thin)
        self.assertEqual(rc, 1)
        self.assertIn("FAIL approaches", out)
        thick = thin.replace("APPROACH 1:", "APPROACH 1: extend invoices\nAPPROACH 2: separate ledger")
        rc, out = self.send(thick, ledger=True)
        self.assertEqual(rc, 0, out)

    def test_bad_citation_fails_and_unverified_passes(self):
        bad = (
            "Path: Bounded - fix the helper.\n"
            "Out of scope: no rewrite.\n"
            "Assumptions: one caller.\n"
            "src/app.py:40 - missing - \"return pool.get(url)\"\n"
            "Approve this design?\n"
        )
        rc, out = self.send(bad)
        self.assertEqual(rc, 1)
        self.assertIn("FAIL cite", out)
        rc, out = self.send(bad.replace("missing -", "missing unverified -"), ledger=True)
        self.assertEqual(rc, 0, out)

    def test_real_citation_passes(self):
        text = (
            "Path: Bounded - name the helper.\n"
            "Out of scope: no rewrite.\n"
            "Assumptions: one caller.\n"
            "src/app.py:4 - returns the pool - \"return pool.get(url)\" F-1\n"
            "Approve this design?\n"
        )
        path = self.ledger([{"id": "F-1", "status": "OK", "kind": "file",
                             "loc": "src/app.py:4", "text": "return pool.get(url)"}])
        rc, out = self.send(text, ledger=path)
        self.assertEqual(rc, 0, out)

    def test_undated_url_fails(self):
        text = (
            "Path: Spike - which client.\n"
            "See https://docs.example.org/client for the API.\n"
        )
        rc, out = self.send(text)
        self.assertEqual(rc, 1)
        self.assertIn("FAIL evidence", out)

    def test_dated_url_passes(self):
        text = (
            "Path: Spike - which client.\n"
            "The client added retries (https://docs.example.org/client) (2026-08-01).\n"
        )
        rc, out = self.send(text)
        self.assertEqual(rc, 0, out)

    def test_large_code_fence_fails_until_approved(self):
        body = "\n".join("print(%d)" % i for i in range(41))
        text = "Path: Bounded - show the shape.\n```python\n" + body + "\n```\n"
        rc, out = self.send(text)
        self.assertEqual(rc, 1)
        self.assertIn("FAIL fence", out)
        rc, out = self.send(text, ["--approved"])
        self.assertEqual(rc, 0, out)

    def test_new_subsystem_on_bounded_fails(self):
        text = (
            "Path: Bounded - add it.\n"
            "This adds a new subsystem beside the api.\n"
            "Out of scope: no ui.\n"
            "Assumptions: one db.\n"
            "Approve this design?\n"
        )
        rc, out = self.send(text)
        self.assertEqual(rc, 1)
        self.assertIn("FAIL class", out)
        rc, out = self.send(text.replace("adds a new subsystem", "is not a new subsystem"), ledger=True)
        self.assertEqual(rc, 0, out)

    def test_handoff_line_passes(self):
        rc, out = self.send(
            "Not a design task - handing to z-systematic-debugging because the tests fail.\n")
        self.assertEqual(rc, 0, out)

    def test_design_without_a_ledger_fails(self):
        text = (
            "Path: Bounded - add a flag.\n"
            "Out of scope: none.\n"
            "Assumptions: one caller.\n"
            "Approve this design?\n"
        )
        rc, out = self.send(text)
        self.assertEqual(rc, 1)
        self.assertIn("FAIL ledger", out)

    def test_dated_url_without_a_fact_fails_bind(self):
        text = (
            "Path: Bounded - which client.\n"
            "Out of scope: none.\n"
            "Assumptions: one caller.\n"
            "The client added retries (https://docs.example.org/client) (2026-08-01).\n"
            "Approve this design?\n"
        )
        rc, out = self.send(text, ledger=True)
        self.assertEqual(rc, 1, out)
        self.assertIn("FAIL fact", out)
        path = self.ledger([{"id": "F-1", "status": "OK", "kind": "web",
                             "loc": "https://docs.example.org/client", "text": "retries"}])
        fixed = text.replace("(2026-08-01).", "(2026-08-01) F-1.")
        rc, out = self.send(fixed, ledger=path)
        self.assertEqual(rc, 0, out)

    def test_pick_mismatch_fails(self):
        text = (
            "Path: Architectural - new billing subsystem.\n"
            "APPROACH 1: extend invoices A1\n"
            "APPROACH 2: separate ledger\n"
            "Out of scope: no tax filing.\n"
            "Assumptions: one currency.\n"
            "Approve this design?\n"
        )
        path = self.ledger()
        rc, out = self.send(text, extra=["--pick", "A2"], ledger=path)
        self.assertEqual(rc, 1, out)
        self.assertIn("FAIL pick", out)

    def test_unproven_web_fact_withholds_the_two_point_bonus(self):
        option = {"id": "A1", "atoms_hit": ["must ship"], "out_of_scope": "",
                  "fact_ids": ["F-1"], "new_deps": [], "assumptions": []}
        facts = {f["id"]: f for f in decide.load_ledger(self.ledger([
            {"id": "F-1", "status": "UNPROVEN", "kind": "web",
             "loc": "https://docs.example.org/client", "text": "retries"}]))["facts"]}
        self.assertEqual(decide.score_option(option, ["must ship"], facts, [], []), 3)
        ok = {f["id"]: f for f in decide.load_ledger(self.ledger([
            {"id": "F-1", "status": "OK", "kind": "web",
             "loc": "https://docs.example.org/client", "text": "retries"}]))["facts"]}
        self.assertEqual(decide.score_option(option, ["must ship"], ok, [], []), 5)


class StampGateTests(unittest.TestCase):
    """Under a slow stamp the engine picks: SLOW asks nobody, so no question mark."""

    AUTO = "AUTO\nDECISION pick=A auto=1\n"

    def repo(self, mode):
        """A temporary git repo whose brainstorming stamp is `mode`; None writes no stamp."""
        root = tempfile.mkdtemp(prefix="bs_stamp_")
        self.addCleanup(shutil.rmtree, root, True)
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        if mode is not None:
            os.makedirs(os.path.join(root, ".brainstorm", "drafts"))
            with open(os.path.join(root, ".brainstorm", "drafts", "mode.json"), "w",
                      encoding="utf-8") as fh:
                fh.write(json.dumps(_fresh({"mode": mode})) + "\n")
        return root

    def draft(self, count):
        return "Path unchanged: Architectural\n\n" + " ".join(
            "Q%d?" % number for number in range(1, count + 1)) + "\n"

    def note(self):
        """A SLOW design note: the approaches, the pick, no question mark."""
        return ("Path unchanged: Architectural\n\nAPPROACH 1: a\nAPPROACH 2: b\n"
                "Pick B, the scored leader.\n"
                "Assumptions: every open point was researched; none is left.\n"
                "Out of scope: nothing.\n")

    def slow_send(self, text, pick=None):
        root = self.repo("slow")
        args = ["send", "--root", ".", "--ledger", os.path.join(root, "ledger.json")]
        if pick:
            args += ["--pick", pick]
        return run(args, text, cwd=root)

    def test_an_auto_block_is_approved_under_a_slow_stamp(self):
        # 2026-11-27: SLOW decides, so the engine's pick is the approval.
        rc, out = run(["approve", "--asked", "design"], self.AUTO, cwd=self.repo("slow"))
        self.assertEqual(rc, 0, out)
        self.assertIn("RESULT approve yes", out)

    def test_an_auto_block_still_approves_under_a_fast_stamp(self):
        rc, out = run(["approve", "--asked", "design"], self.AUTO, cwd=self.repo("fast"))
        self.assertEqual(rc, 0, out)
        self.assertIn("RESULT approve yes", out)

    def test_an_auto_block_still_approves_with_no_stamp(self):
        rc, out = run(["approve", "--asked", "design"], self.AUTO, cwd=self.repo(None))
        self.assertEqual(rc, 0, out)
        self.assertIn("RESULT approve yes", out)

    def test_one_question_mark_fails_under_a_slow_stamp(self):
        rc, out = self.slow_send(self.draft(1))
        self.assertEqual(rc, 1, out)
        self.assertIn("FAIL questions - 1 question marks (max 0); SLOW asks nobody", out)

    def test_the_approve_line_fails_under_a_slow_stamp(self):
        rc, out = self.slow_send(self.note() + "Approve this design?\n", pick="B")
        self.assertEqual(rc, 1, out)
        self.assertIn("FAIL approve - SLOW asks nobody", out)

    def test_a_status_line_under_a_slow_stamp_needs_no_design_shape(self):
        rc, out = self.slow_send("Path unchanged: Architectural\n\nThree explorers are running.\n")
        self.assertEqual(rc, 0, out)
        self.assertIn("RESULT send fail=0", out)

    def test_the_design_note_passes_with_its_pick_under_a_slow_stamp(self):
        rc, out = self.slow_send(self.note(), pick="B")
        self.assertEqual(rc, 0, out)
        self.assertIn("RESULT send fail=0", out)

    def test_the_slow_design_note_still_needs_scope_and_assumptions(self):
        for missing in ("Out of scope", "Assumptions"):
            with self.subTest(missing=missing):
                text = "\n".join(line for line in self.note().splitlines()
                                 if not line.startswith(missing))
                rc, out = self.slow_send(text, pick="B")
                self.assertEqual(rc, 1, out)
                self.assertIn("FAIL", out)

    def test_send_still_fails_five_questions_with_no_stamp(self):
        rc, out = run(["send", "--root", "."], self.draft(5), cwd=self.repo(None))
        self.assertEqual(rc, 1, out)
        self.assertIn("FAIL questions", out)


class ApproveTests(unittest.TestCase):
    def approve(self, text, asked="design"):
        return run(["approve", "--asked", asked], text)

    def test_soft_agreement_is_not_approval(self):
        for reply in ("sounds good", "ok", "looks good", "lgtm"):
            rc, out = self.approve(reply)
            self.assertEqual(rc, 1, reply)
            self.assertIn("soft agreement", out)

    def test_yes_on_the_design_is_approval(self):
        rc, out = self.approve("yes, keep the CSV default")
        self.assertEqual(rc, 0, out)
        self.assertIn("RESULT approve yes", out)

    def test_yes_on_a_side_question_is_not_approval(self):
        rc, out = self.approve("yes, keep the CSV default", asked="other")
        self.assertEqual(rc, 1)
        self.assertIn("side question", out)

    def test_revise_wins_over_approve(self):
        rc, out = self.approve("Approve, but revise the cache section")
        self.assertEqual(rc, 1)
        self.assertIn("revision", out)

    def test_narrative_approved_does_not_count(self):
        rc, out = self.approve("yesterday we approved the old schema, but I have questions")
        self.assertEqual(rc, 1)

    def test_vietnamese_approval_token(self):
        rc, out = self.approve("\u0111\u1ed3ng \u00fd, l\u00e0m ph\u1ea7n export")
        self.assertEqual(rc, 0, out)

    def test_bare_option_one_counts(self):
        rc, out = self.approve("1")
        self.assertEqual(rc, 0, out)
        rc, out = self.approve("1. use postgres")
        self.assertEqual(rc, 1)


class RouteTests(unittest.TestCase):
    def route(self, text):
        return run(["route"], text)

    def test_feature_request_is_none(self):
        rc, out = self.route("add a login endpoint to the existing api")
        self.assertEqual(rc, 0)
        self.assertIn("RESULT route name=none", out)

    def test_traceback_routes_to_debugging(self):
        rc, out = self.route("the login tests fail with a traceback")
        self.assertIn("ROUTE z-systematic-debugging", out)
        self.assertEqual(rc, 0)

    def test_no_bugs_does_not_route(self):
        rc, out = self.route("confirm there are no bugs in the export")
        self.assertIn("name=none", out)
        self.assertEqual(rc, 0)

    def test_readme_alone_routes_to_docs(self):
        rc, out = self.route("please update the README")
        self.assertIn("ROUTE z-doc-generator", out)

    def test_readme_plus_a_feature_stays_here(self):
        rc, out = self.route("add a settings page and update the readme")
        self.assertIn("name=none", out)

    def test_commit_message_routes(self):
        rc, out = self.route("write a commit message for this branch")
        self.assertIn("ROUTE z-git-diff-summary", out)

    def test_viable_product_routes(self):
        rc, out = self.route("is this product viable")
        self.assertIn("ROUTE z-idea-to-spec", out)
        rc, out = self.route("add a viable cache to the existing client")
        self.assertIn("name=none", out)

    def test_approved_plan_routes_to_dev_team(self):
        rc, out = self.route("implement the approved plan")
        self.assertIn("ROUTE z-dev-team", out)

    def test_write_the_plan_routes(self):
        rc, out = self.route("the design is approved, write the plan")
        self.assertIn("ROUTE z-writing-plans", out)


class IntakeAndCloseTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="bs_gate_")
        os.makedirs(os.path.join(self.root, "src"))
        with open(os.path.join(self.root, "src", "app.py"), "w", encoding="utf-8") as fh:
            fh.write("import os\n\ndef connect(url):\n    return pool.get(url)\n\nclass Pool:\n    pass\n")

    def test_intake_checks_cites_and_web_in_one_call(self):
        text = (
            'src/app.py:4 - connect uses the pool - "return pool.get(url)"\n'
            'the registry serves json — A — https://pypi.org/pypi/x/json — 2026-10-01 — "return pool.get(url)"\n'
        )
        rc, out = run(["intake", "--root", self.root], text)
        self.assertEqual(rc, 0, out)
        self.assertIn("RESULT cites ok=1", out)
        self.assertIn("RESULT web ok=1", out)
        self.assertIn("RESULT intake done", out)

    def _ledger_and_options(self):
        ledger = os.path.join(self.root, "ledger.json")
        options = os.path.join(self.root, "options.json")
        with open(ledger, "w", encoding="utf-8") as fh:
            fh.write('{"facts": [], "atoms": []}\n')
        with open(options, "w", encoding="utf-8") as fh:
            json.dump([{"id": "reuse-pool", "text": "reuse the pool"}], fh)
        return ledger, options

    def test_close_scores_from_the_options_file_not_an_empty_stdin(self):
        ledger, options = self._ledger_and_options()
        stdin = "## BREAKERS\nOPTION: reuse-pool\nNO-BREAK\ncheck: true\n"
        rc, out = run(
            ["close", "--root", self.root, "--ledger", ledger, "--options", options],
            stdin, cwd=self.root)
        self.assertEqual(rc, 0, out)
        self.assertIn("DECISION pick=reuse-pool", out)
        self.assertNotIn("DECISION stop", out)
        self.assertNotIn("RESULT send", out)

    def test_close_send_fails_when_the_draft_omits_the_pick(self):
        ledger, options = self._ledger_and_options()
        stdin = (
            "## BREAKERS\n"
            "OPTION: reuse-pool\n"
            "NO-BREAK\n"
            "check: true\n"
            "\n"
            "## DRAFT\n"
            "Path: Bounded - existing pool flow\n"
            "Approve this design?\n"
            "Assuming the existing pool stays.\n"
            "Out of scope: a new service.\n"
        )
        rc, out = run(
            ["close", "--root", self.root, "--ledger", ledger, "--options", options],
            stdin, cwd=self.root)
        self.assertEqual(rc, 1, out)
        self.assertIn("DECISION pick=reuse-pool", out)
        self.assertIn("FAIL pick", out)
        self.assertIn("RESULT close fail=1", out)


SKILL_MD = os.path.join(os.path.dirname(CHECK), "..", "SKILL.md")
ARCH_MD = os.path.join(os.path.dirname(CHECK), "..", "architectural.md")


class SlowProseTests(unittest.TestCase):
    """The SLOW prose of z-brainstorming agrees with what the engine prints (review, 2026-11-27)."""

    @staticmethod
    def flat(path):
        with open(path, encoding="utf-8") as fh:
            return " ".join(fh.read().split())

    def test_no_prose_keys_a_wait_on_the_pace_line_fast_prints(self):
        # A wait keyed on the `PACE: full` label would stall a run (until 10.18
        # the FAST prelude printed it); no pace starts the wait any more.
        for path in (SKILL_MD, ARCH_MD):
            text = self.flat(path)
            self.assertNotIn("non-SLOW `PACE: full` pace", text, path)
            self.assertNotIn("ask.py wait", text, path)

    def test_the_slow_approval_names_the_fitted_widths(self):
        # A Width direct or Width short NEXT line orders the edit and starts no
        # chain, so it is the approval there; hard rule 1 must not forbid it.
        text = self.flat(SKILL_MD)
        for anchor in ("Under SLOW the approval is", "Under SLOW `ask.py chain` prints the approval"):
            self.assertIn(anchor, text)
            self.assertIn("Width direct", text[text.index(anchor):text.index(anchor) + 400])

    def test_the_design_only_stop_comes_before_the_chain_order(self):
        order = "handoff.py next --self z-brainstorming --event architectural-approved"
        for path in (SKILL_MD, ARCH_MD, os.path.join(os.path.dirname(ARCH_MD),
                                                     "spec-document-reviewer-prompt.md")):
            text = self.flat(path)
            self.assertIn("design-only request", text, path)
            self.assertIn("slow-done", text, path)
            if order in text:
                self.assertLess(text.index("design-only request stops after its answer or its spec"),
                                text.index(order), path)

    def test_send_with_pick_always_names_the_ledger(self):
        # Under a slow stamp a draft sent with --pick is a design message and
        # fails without --ledger; the prose must print the full form.
        for path in (SKILL_MD, ARCH_MD):
            self.assertNotIn("send --pick", self.flat(path), path)

    def test_the_description_gives_slow_no_approval_gate(self):
        with open(SKILL_MD, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
        description = next(line for line in lines if line.startswith("description:"))
        self.assertIn("unless FAST or SLOW is on", description)
        self.assertLessEqual(len(description[len('description: "'):-1]), 1024)
        self.assertIn("`MODE fast` and `MODE slow` do not ask", " ".join(lines))


if __name__ == "__main__":
    unittest.main()
