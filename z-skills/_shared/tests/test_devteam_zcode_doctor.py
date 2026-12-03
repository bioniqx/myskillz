import argparse
import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
GLM = os.path.dirname(os.path.dirname(HERE))
SCRIPTS = os.path.join(GLM, "z-dev-team", "scripts")
sys.path.insert(0, SCRIPTS)


def load_devteam():
    spec = importlib.util.spec_from_file_location("devteam_zc", os.path.join(SCRIPTS, "devteam.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


dt = load_devteam()

ZCODE_AGENTS = ("z-code-reviewer", "z-investigator", "z-programmer-lite",
                "z-programmer-strong", "z-spot-reviewer", "z-team-leader")
ALLOWED_KEYS = {"name", "description", "model", "thoughtLevel", "color", "tools",
                "disallowedTools", "maxTurns", "background", "injectAgentsMd", "mcpServers"}
BAD_KEYS = ("effort:", "hooks:", "mode:", "permissionMode:", "steps:",
            "omitClaudeMd:", "variant:", "memory:", "isolation:", "temperature:")
AGENTS_SRC = os.path.join(os.path.dirname(SCRIPTS), "agents")
GUARD_CMD = "python3 " + os.path.join(SCRIPTS, "guard.py") + " zcode"
OLD_DOCTOR_GUARD_CMD = "python3 /old/doctor/path/guard.py zcode"


def frontmatter(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read().split("\n---\n")[0]


def fm_keys(fm):
    keys = set()
    for line in fm.splitlines():
        if not line.strip() or line.lstrip().startswith("#") or line[:1] in (" ", "\t"):
            continue
        if ":" in line:
            keys.add(line.split(":", 1)[0].strip())
    return keys


class TestDevteamZcodeDoctor(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.home = os.path.join(self.tmp, "home")
        self.repo = os.path.join(self.tmp, "repo")
        for d in (self.home, self.repo):
            os.makedirs(d)
        for args in (["init", "-q"],
                     ["-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
                      "commit", "-q", "--allow-empty", "-m", "init"]):
            subprocess.run(["git"] + args, cwd=self.repo, check=True, capture_output=True)
        self.old = os.getcwd()
        os.chdir(self.repo)
        self.env = mock.patch.dict(os.environ, {"HOME": self.home, "GLM_FLASH": ""})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        os.chdir(self.old)
        shutil.rmtree(self.tmp)

    def zfix(self):
        ns = argparse.Namespace(fix=True, harness="zcode")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            dt.doctor_zcode(ns, self.repo)
        return buf.getvalue()

    def cdoctor(self, fix=False):
        ns = argparse.Namespace(fix=fix, harness="zcode")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            dt.cmd_doctor(ns)
        return buf.getvalue()

    @staticmethod
    def source_text(name):
        with open(os.path.join(AGENTS_SRC, name + ".md"), encoding="utf-8") as fh:
            return fh.read()

    def test_source_agents_follow_the_session_model(self):
        """A model id would freeze the lane. thoughtLevel stays as the intended effort."""
        levels = {
            "z-programmer-lite": "high",
            "z-programmer-strong": "max",
            "z-code-reviewer": "high",
            "z-spot-reviewer": "max",
            "z-investigator": "high",
            "z-team-leader": "max",
        }
        for name, level in levels.items():
            fm = frontmatter(os.path.join(AGENTS_SRC, name + ".md"))
            self.assertNotRegex(fm, r"(?m)^model:", name)
            self.assertIn("\nthoughtLevel: %s\n" % level, fm, name)
            self.assertTrue(fm.rstrip().endswith("\ninjectAgentsMd: false"), name)

    def test_zcode_agent_text_is_the_repo_file_verbatim(self):
        for name in ZCODE_AGENTS:
            self.assertEqual(dt.zcode_agent_text(AGENTS_SRC, name), self.source_text(name), name)

    def test_deepseek_pin_file_stamps_agent_model_and_keeps_effort(self):
        pin_dir = os.path.join(self.home, ".zcode")
        os.makedirs(pin_dir)
        with open(os.path.join(pin_dir, "z-flash"), "w", encoding="utf-8") as fh:
            fh.write("deepseek\n")
        text = dt.zcode_agent_text(AGENTS_SRC, "z-programmer-strong")
        self.assertNotRegex(text.split("\n---\n", 1)[0], r"(?m)^model:")
        self.assertIn("\nthoughtLevel: max\n", text)

    def test_fix_installs_six_agents_with_zcode_frontmatter(self):
        out = self.zfix()
        self.assertIn("harness zcode", out)
        agents_dir = os.path.join(self.home, ".zcode", "agents")
        self.assertEqual(sorted(os.listdir(agents_dir)),
                         sorted(name + ".md" for name in ZCODE_AGENTS))
        for name in ZCODE_AGENTS:
            with open(os.path.join(agents_dir, name + ".md"), encoding="utf-8") as fh:
                self.assertEqual(fh.read(), self.source_text(name), name)
            fm = frontmatter(os.path.join(agents_dir, name + ".md"))
            self.assertTrue(fm_keys(fm) <= ALLOWED_KEYS, (name, sorted(fm_keys(fm) - ALLOWED_KEYS)))
            for alias in ("haiku", "sonnet", "opus"):
                self.assertNotIn("\nmodel: " + alias, "\n" + fm, (name, alias))
            for bad in BAD_KEYS:
                self.assertNotIn("\n" + bad, "\n" + fm, (name, bad))
        self.assertFalse(os.path.exists(os.path.join(self.repo, ".claude", "settings.local.json")))
        self.assertFalse(os.path.exists(os.path.join(self.home, ".claude", "settings.local.json")))

    def test_fix_writes_no_hooks_and_removes_the_dead_ones(self):
        """ZCode runs no hooks in subagent sessions: the doctor writes no guard entries and on
        --fix removes the dead ones an older doctor merged in; user hooks and keys survive."""
        cli = os.path.join(self.home, ".zcode", "cli")
        os.makedirs(cli, exist_ok=True)
        cfg_path = os.path.join(cli, "config.json")
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump({"plugins": {"theme": {"enabled": True}}, "model": "acct/Main",
                       "hooks": {"enabled": True, "events": {
                           "PreToolUse": [
                               {"matcher": "Write|Edit",
                                "hooks": [{"type": "process", "command": OLD_DOCTOR_GUARD_CMD}]},
                               {"matcher": "Bash",
                                "hooks": [{"type": "process", "command": OLD_DOCTOR_GUARD_CMD},
                                          {"type": "process", "command": "user-tool"}]},
                           ],
                           "Stop": [{"hooks": [{"type": "process", "command": OLD_DOCTOR_GUARD_CMD}]}],
                           "Notification": [{"hooks": [{"type": "process", "command": "user-notify"}]}]},
                           "PreToolUse": [{"hooks": [{"type": "process", "command": OLD_DOCTOR_GUARD_CMD}]}]}}, f)
        out = self.zfix()
        with open(cfg_path, encoding="utf-8") as f:
            cfg = json.load(f)
        self.assertEqual(cfg["plugins"], {"theme": {"enabled": True}})
        self.assertEqual(cfg["model"], "acct/Main")
        hooks = cfg.get("hooks") or {}
        self.assertTrue(hooks["enabled"])                       # hooks.enabled is untouched
        events = hooks.get("events") or {}
        self.assertEqual(events.get("PreToolUse"),
                         [{"matcher": "Bash", "hooks": [{"type": "process", "command": "user-tool"}]}])
        self.assertEqual(events.get("Notification"),
                         [{"hooks": [{"type": "process", "command": "user-notify"}]}])
        self.assertEqual(events.get("Stop"), [])                # emptied matchers are dropped
        self.assertEqual(hooks.get("PreToolUse"), [])           # legacy unwrapped key, emptied
        raw = open(cfg_path, encoding="utf-8").read()
        self.assertNotIn("guard.py", raw)                       # no guard entry written or kept
        self.assertIn("hooks: not used on zcode (subagent sessions run no hooks; "
                      "lanes finish with devteam.py done)", out)
        self.assertIn("hooks: removed 4 dead guard.py hook entries from %s" % cfg_path, out)
        with open(cfg_path + ".devteam-bak", encoding="utf-8") as f:    # the user's file: the pre-edit copy stays
            self.assertIn(OLD_DOCTOR_GUARD_CMD, f.read())
        self.assertIn("previous copy: %s.devteam-bak" % cfg_path, out)

    def test_a_clean_config_stays_untouched_and_gets_no_removal_line(self):
        cli = os.path.join(self.home, ".zcode", "cli")
        os.makedirs(cli, exist_ok=True)
        cfg_path = os.path.join(cli, "config.json")
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump({"hooks": {"enabled": True, "events": {
                "Notification": [{"hooks": [{"type": "process", "command": "user-notify"}]}]}}}, f)
        before = open(cfg_path, encoding="utf-8").read()
        out = self.zfix()
        self.assertEqual(open(cfg_path, encoding="utf-8").read(), before)
        self.assertNotIn("removed", out)
        self.assertIn("hooks: not used on zcode", out)

    def test_changed_files_are_replaced_in_place_without_bak(self):
        agents_dir = os.path.join(self.home, ".zcode", "agents")
        cfg_path = os.path.join(self.home, ".zcode", "cli", "config.json")
        cli_dir = os.path.dirname(cfg_path)
        os.makedirs(cli_dir, exist_ok=True)   # the doctor only rewrites a config that exists
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump({"model": "acct/Main"}, f)
        self.zfix()
        agent = os.path.join(agents_dir, "z-programmer-strong.md")
        want = dt.zcode_agent_text(AGENTS_SRC, "z-programmer-strong")
        with open(agent, "a", encoding="utf-8") as f:
            f.write("my edit\n")
        with open(cfg_path, encoding="utf-8") as f:
            cfg = json.load(f)
        cfg["userKey"] = "keep me"
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
        self.zfix()
        with open(agent, encoding="utf-8") as f:
            self.assertEqual(f.read(), want)
        with open(cfg_path, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["userKey"], "keep me")
        baks = sorted([f for f in os.listdir(agents_dir) if f.endswith(".bak")] +
                      [f for f in os.listdir(os.path.dirname(cfg_path)) if f.endswith(".bak")])
        self.assertFalse(baks, baks)

    def test_remove_hooks_counts_both_shapes_and_leaves_foreign_hooks(self):
        """_zcode_remove_hooks: guard commands under matchers AND bare hook objects are counted;
        a matcher entry that loses every hook is dropped, one that keeps a user hook survives."""
        installed = "python3 " + os.path.expanduser("~/.zcode/skills/z-dev-team/scripts/guard.py") + " zcode"
        repo = "python3 " + os.path.join(SCRIPTS, "guard.py") + " zcode"
        cfg = {"hooks": {"enabled": True, "events": {
            "PreToolUse": [
                {"matcher": "Write|Edit", "hooks": [{"type": "process", "command": installed}]},
                {"matcher": "Bash", "hooks": [{"type": "process", "command": repo},
                                              {"type": "process", "command": "user-tool"}]},
            ],
            "Stop": [
                {"hooks": [{"type": "process", "command": installed}]},
                {"hooks": [{"type": "process", "command": repo}]},
                {"type": "process", "command": repo},       # bare hook object, no matcher
                {"type": "process", "command": "user-stop"},
            ],
        }}}
        cfg_path = os.path.join(self.home, ".zcode", "cli", "config.json")
        os.makedirs(os.path.dirname(cfg_path), exist_ok=True)
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump(cfg, f)
        removed = dt._zcode_remove_hooks(cfg_path)
        self.assertEqual(removed, 5)
        with open(cfg_path, encoding="utf-8") as f:
            events = json.load(f)["hooks"]["events"]
        self.assertEqual(events["PreToolUse"],
                         [{"matcher": "Bash", "hooks": [{"type": "process", "command": "user-tool"}]}])
        self.assertEqual(events["Stop"], [{"type": "process", "command": "user-stop"}])
        self.assertEqual(json.load(open(cfg_path, encoding="utf-8"))["hooks"]["enabled"], True)

    def test_remove_hooks_is_zero_on_missing_or_broken_config(self):
        cfg_path = os.path.join(self.home, ".zcode", "cli", "config.json")
        self.assertEqual(dt._zcode_remove_hooks(cfg_path), 0)      # missing file
        os.makedirs(os.path.dirname(cfg_path), exist_ok=True)
        with open(cfg_path, "w", encoding="utf-8") as f:
            f.write("{not json")
        self.assertEqual(dt._zcode_remove_hooks(cfg_path), 0)      # unparseable: untouched
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump({"hooks": {"enabled": True}}, f)
        before = open(cfg_path, encoding="utf-8").read()
        self.assertEqual(dt._zcode_remove_hooks(cfg_path), 0)      # no hooks key: no rewrite
        self.assertEqual(open(cfg_path, encoding="utf-8").read(), before)

    def test_rerun_is_a_noop(self):
        agents_dir = os.path.join(self.home, ".zcode", "agents")
        cli_dir = os.path.join(self.home, ".zcode", "cli")
        os.makedirs(cli_dir, exist_ok=True)   # the doctor only rewrites a config that exists
        with open(os.path.join(cli_dir, "config.json"), "w", encoding="utf-8") as f:
            json.dump({"hooks": {"enabled": True, "events": {
                "Notification": [{"hooks": [{"type": "process", "command": "user-notify"}]}]}}}, f)
        self.zfix()
        cfg_path = os.path.join(cli_dir, "config.json")
        agent = os.path.join(agents_dir, "z-programmer-strong.md")
        with open(agent, encoding="utf-8") as f:
            agent_before = f.read()
        with open(cfg_path, encoding="utf-8") as f:
            cfg_before = f.read()
        self.zfix()
        with open(agent, encoding="utf-8") as f:
            self.assertEqual(f.read(), agent_before)
        with open(cfg_path, encoding="utf-8") as f:
            self.assertEqual(f.read(), cfg_before)
        baks = sorted([f for f in os.listdir(agents_dir) if f.endswith(".bak")] +
                      [f for f in os.listdir(cli_dir) if f.endswith(".bak")])
        self.assertFalse(baks, baks)

    def test_cmd_doctor_routes_zcode(self):
        agents_dir = os.path.join(self.home, ".zcode", "agents")
        out = self.cdoctor(fix=True)
        installed = sorted(os.listdir(agents_dir)) if os.path.isdir(agents_dir) else []
        self.assertIn("z-programmer-strong.md", installed)
        self.assertNotIn("z-programmer.md", installed)
        self.assertIn("harness zcode", out)
        self.assertFalse(os.path.exists(os.path.join(self.repo, ".claude", "settings.local.json")))
        report = self.cdoctor(fix=False)
        self.assertIn("harness zcode", report)
        self.assertNotIn("MISSING:", report)
        agent = os.path.join(agents_dir, "z-programmer-strong.md")
        with open(agent, "a", encoding="utf-8") as f:
            f.write("drift\n")
        self.assertIn("STALE: agent z-programmer-strong does not match the source file", self.cdoctor(fix=False))
        self.cdoctor(fix=True)
        with open(agent, encoding="utf-8") as f:
            self.assertEqual(f.read(), self.source_text("z-programmer-strong"))


if __name__ == "__main__":
    unittest.main()
