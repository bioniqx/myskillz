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

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(HERE)), "z-dev-team", "scripts")
sys.path.insert(0, SCRIPTS)

import devteam  # noqa: E402


def four_task_plan():
    """A z-writing-plans plan in the layout plan_tool.py writes: Contracts, then Execution Waves,
    then one `### TNN` task body with its files and step checkboxes."""
    return "\n".join([
        "# Widget refactor",
        "",
        "## Contracts",
        "",
        "#### T01: widget core",
        "- Files: `src/widget.py`, `tests/test_widget.py`",
        "",
        "#### T02: widget naming",
        "- Depends: `T01`",
        "- Files: `src/name.py`, `tests/test_name.py`",
        "",
        "#### T03: widget docs",
        "- Depends: `T01`",
        "- Files: `docs/widget.md`",
        "",
        "#### T04: widget config",
        "- Depends: `T01`",
        "- Files: `src/widget.ini`",
        "",
        "<!-- TASKS -->",
        "",
        "## Execution Waves",
        "",
        "<!-- WAVES -->",
        "- **Wave 1:** T01, T03",
        "- **Wave 2:** T02",
        "<!-- /WAVES -->",
        "",
        "### T01: widget core [P]",
        "",
        "**Depends:** —",
        "",
        "**Files:**",
        "- Modify: `src/widget.py` (only `render`)",
        "- Create: `tests/test_widget.py`",
        "",
        "- [ ] **Step 1: write a failing test: widget(21) returns 42**",
        "- [ ] **Step 2: Run the tests to verify they fail**",
        "",
        "```python",
        "# a comment inside code, not a heading that ends the task",
        "## not a heading either",
        "```",
        "",
        "- [ ] **Step 3: implement widget so the test passes**",
        "- [ ] **Step 4: Commit**",
        "",
        "### T02: widget naming",
        "",
        "**Depends:** T01",
        "",
        "**Files:**",
        "- Create: `src/name.py`",
        "- Create: `tests/test_name.py`",
        "",
        "- [ ] **Step 1: Write the failing tests**",
        "- [ ] **Step 2: name(w) returns \"widget-42\" for widget(21)**",
        "- [ ] **Step 3: Run the full suite**",
        "- [ ] **Step 4: Commit**",
        "",
        "### T03: widget docs",
        "",
        "**Depends:** T01",
        "",
        "**Files:**",
        "- Update: `docs/widget.md`",
        "",
        "- [ ] **Step 1: document the widget(21) -> 42 contract**",
        "",
        "### T04: widget config",
        "",
        "**Depends:** T01",
        "",
        "**Files:**",
        "- Create: `src/widget.ini`",
        "",
        "- [ ] **Step 1: Run the installer tests**",
        "- [ ] **Step 2: Commit**",
        "",
        "## Notes",
        "",
        "- Files: `not-a-task-file.md`",
    ]) + "\n"


class AdoptWritingPlan(unittest.TestCase):
    """`adopt` turns a z-writing-plans Markdown plan into an engine plan, deterministically: the
    lanes get the plan's own task bodies, criteria are behaviours rather than process steps, and a
    slice with no test path still carries evidence the engine can run."""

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
        self.addCleanup(os.chdir, self.old)
        self.dest = Path(self.repo) / ".claude" / "dev-team" / "plan.md"
        self.bodies = Path(self.repo) / ".claude" / "dev-team" / "bodies"

    def adopt(self, text, test=None):
        plan = os.path.join(self.tmp, "plan.md")
        with open(plan, "w", encoding="utf-8") as fh:
            fh.write(text)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            devteam.cmd_adopt(argparse.Namespace(plan=plan, test=test))
        return buf.getvalue()

    def slices(self, text, test=None):
        out = self.adopt(text, test)
        return out, {s["id"]: s for s in devteam.extract_plan(str(self.dest))["slices"]}

    def test_a_plan_maps_to_one_slice_per_task(self):
        out, by = self.slices(four_task_plan())
        self.assertIn("T01 code files=2 deps=- steps=4 criteria=2", out)
        self.assertIn("T03 docs files=1 deps=T01 steps=1 criteria=1", out)
        self.assertIn("T04 chore files=1 deps=T01 steps=2 criteria=2", out)
        self.assertIn("NOTE: commands.test is none", out)   # no --test: the conductor must fill it in
        self.assertIn("NEXT: python3 ", out)
        self.assertIn("start .claude/dev-team/plan.md", out)
        plan = devteam.extract_plan(str(self.dest))
        text = self.dest.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# Widget refactor"))     # the original is kept verbatim
        self.assertIn("```json", text)
        self.assertEqual(plan["request"], "Widget refactor")
        self.assertEqual(plan["profile"], "balanced")
        self.assertEqual(plan["commands"]["test"], "none")
        self.assertEqual([s["id"] for s in plan["slices"]], ["T01", "T02", "T03", "T04"])
        t1 = by["T01"]
        self.assertEqual(t1["title"], "widget core")                # the [P] marker is not part of it
        self.assertEqual(t1["files"], ["src/widget.py", "tests/test_widget.py"])   # once each, no annotation span
        self.assertEqual(by["T02"]["deps"], ["T01"])
        self.assertTrue(all(s["risk"] == "low" for s in plan["slices"]))
        self.assertTrue(all(s["size"] == "small" for s in plan["slices"]))

    def test_criteria_are_behaviours_not_process_steps_or_markup(self):
        _out, by = self.slices(four_task_plan())
        self.assertEqual(by["T01"]["criteria"], ["widget(21) returns 42", "implement widget so the test passes"])
        self.assertEqual(by["T02"]["criteria"], ['name(w) returns "widget-42" for widget(21)'])
        self.assertEqual(by["T03"]["criteria"], ["document the widget(21) -> 42 contract"])
        for s in by.values():                 # neither the checkbox, the bold markers nor Step N
            for c in s["criteria"]:
                self.assertNotIn("[ ]", c)
                self.assertNotIn("**", c)
                self.assertFalse(c.lower().startswith("step "), c)

    def test_a_task_whose_every_step_is_process_keeps_them_and_says_so(self):
        out, by = self.slices(four_task_plan())
        self.assertEqual(by["T04"]["criteria"], ["Run the installer tests", "Commit"])
        self.assertEqual(out.count("reads as process"), 1)
        self.assertIn("NOTE: every step of T04 reads as process (run, commit) — sharpen "
                      "their `criteria` in .claude/dev-team/plan.md before `start`.", out)

    def test_each_lane_gets_its_own_task_body_as_context(self):
        self.adopt(four_task_plan())
        t1 = (self.bodies / "T01.md").read_text(encoding="utf-8")
        self.assertTrue(t1.startswith("### T01: widget core\n\n**Depends:** —"), t1[:60])
        self.assertIn("- [ ] **Step 3: implement widget so the test passes**", t1)
        self.assertIn("## not a heading either", t1)      # a heading inside code stays in the body
        self.assertNotIn("### T02", t1)                   # the next task is not part of it
        t4 = (self.bodies / "T04.md").read_text(encoding="utf-8")
        self.assertNotIn("not-a-task-file.md", t4)       # text after the task sections belongs to no task
        self.assertNotIn("## Notes", t4)
        self.assertEqual(sorted(p.name for p in self.bodies.iterdir()),
                         ["T01.md", "T02.md", "T03.md", "T04.md"])
        s = next(x for x in devteam.extract_plan(str(self.dest))["slices"] if x["id"] == "T02")
        body_path = str((self.bodies / "T02.md").resolve())       # git's toplevel is the physical path
        self.assertEqual(s["context"], [body_path + "#this task's step-by-step body: its tests and code"])
        self.assertEqual(devteam.context_paths(s), [body_path])   # the launch line carries it
        self.assertIn("Follow its body step by step: RED takes the tests from its test step", s["goal"])

    def test_more_than_six_files_is_large(self):
        text = four_task_plan().replace(
            "- Create: `tests/test_widget.py`",
            "- Create: `tests/test_widget.py`" + "".join(f"\n- Create: `src/extra{i}.py`" for i in range(5)))
        _out, by = self.slices(text)
        self.assertEqual(len(by["T01"]["files"]), 7)
        self.assertEqual(by["T01"]["size"], "large")

    def test_a_slice_without_a_test_path_gets_evidence_the_engine_can_run(self):
        _out, by = self.slices(four_task_plan(), test="pytest -q")
        self.assertNotIn("NOTE: commands.test is none", _out)
        self.assertEqual(by["T03"]["kind"], "docs")                 # every file is a document
        self.assertEqual(by["T03"]["verify"], "ls -- docs/widget.md")
        self.assertEqual(by["T04"]["kind"], "chore")
        self.assertEqual(by["T04"]["verify"], "pytest -q")
        out, by = self.slices(four_task_plan())                     # no --test at all
        self.assertEqual(by["T04"]["verify"], "ls -- src/widget.ini")   # never a literal `none`
        self.assertIn("NOTE: commands.test is none", out)
        self.assertNotIn('"verify": "none"', self.dest.read_text(encoding="utf-8"))

    def test_validation_warnings_are_printed(self):
        # T04 now shares src/name.py with T02, and neither depends on the other
        out, _by = self.slices(four_task_plan().replace("src/widget.ini", "src/name.py"))
        self.assertIn("NOTE: T02↔T04 share a path — they will run one after the other", out)

    def test_refuses_a_plan_that_already_holds_a_slices_block(self):
        text = four_task_plan() + "```json\n{\"slices\": []}\n```\n"
        with self.assertRaises(devteam.DevteamError) as cm:
            self.adopt(text)
        self.assertIn("already holds", str(cm.exception))
        self.assertFalse(self.dest.exists())
        self.assertFalse(self.bodies.exists())

    def test_refuses_a_plan_with_no_task_heads(self):
        with self.assertRaises(devteam.DevteamError) as cm:
            self.adopt("# Notes\n\njust prose, no tasks\n")
        self.assertIn("no `### TNN: name` task heads", str(cm.exception))
        self.assertFalse(self.dest.exists())

    def test_refuses_a_task_with_a_contract_but_no_step_body(self):
        text = four_task_plan().replace(
            "- [ ] **Step 1: document the widget(21) -> 42 contract**", "")
        with self.assertRaises(devteam.DevteamError) as cm:
            self.adopt(text)
        self.assertIn("no `- [ ] **Step N:` checkbox under `### T03`", str(cm.exception))
        self.assertIn("not only its contract", str(cm.exception))
        self.assertFalse(self.dest.exists())
        self.assertFalse(self.bodies.exists())

    def test_refuses_and_writes_nothing_when_the_result_is_invalid(self):
        text = four_task_plan().replace("- Depends: `T01`", "- Depends: `T09`", 1)   # T02: unknown dep
        with self.assertRaises(devteam.DevteamError) as cm:
            self.adopt(text)
        self.assertIn("invalid plan", str(cm.exception))
        self.assertIn("T02: unknown dep T09", str(cm.exception))
        self.assertFalse(self.dest.exists())
        self.assertFalse(self.bodies.exists())

    def test_extract_plan_names_adopt_for_a_writing_plans_file(self):
        plan = os.path.join(self.tmp, "wp.md")
        with open(plan, "w", encoding="utf-8") as fh:
            fh.write(four_task_plan())
        with self.assertRaises(devteam.DevteamError) as cm:
            devteam.extract_plan(plan)
        self.assertIn("(a z-writing-plans plan: run python3 devteam.py adopt <plan> first)",
                      str(cm.exception))


if __name__ == "__main__":
    unittest.main()
