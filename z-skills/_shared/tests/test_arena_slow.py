"""z-arena headless parallel runner + z-brainstorming SLOW arena stage."""
import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
ARENA_RUN = os.path.join(ROOT, "z-arena", "scripts", "arena_run.py")
BRAIN_ARENA = os.path.join(ROOT, "z-brainstorming", "scripts", "arena.py")
ASK = os.path.join(ROOT, "z-brainstorming", "scripts", "ask.py")

for _path in (os.path.join(ROOT, "z-arena", "scripts"), os.path.join(ROOT, "z-arena")):
    if _path not in sys.path:
        sys.path.insert(0, _path)


def _load_runner():
    import importlib.util
    spec = importlib.util.spec_from_file_location("arena_run_under_test", ARENA_RUN)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeArena:
    """Local Z.ai-compatible endpoint that answers each arena prompt by kind."""

    def __init__(self, atom="must ship", fail_first_attack=False, fail_judges=False, delay=0.0):
        self.atom = atom
        self.fail_first_attack = fail_first_attack
        self.fail_judges = fail_judges
        self.delay = delay
        self.calls = []
        self.live = 0
        self.peak = 0
        self.lock = threading.Lock()
        self.attack_failures = 0
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n).decode("utf-8", "replace"))
                prompt = body["messages"][-1]["content"]
                with fake.lock:
                    fake.calls.append(prompt)
                    fake.live += 1
                    fake.peak = max(fake.peak, fake.live)
                try:
                    if fake.delay:
                        time.sleep(fake.delay)
                    text = fake.reply(prompt)
                    data = json.dumps({
                        "choices": [{"message": {"role": "assistant", "content": text}}],
                        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
                    }).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                finally:
                    with fake.lock:
                        fake.live -= 1

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = "http://127.0.0.1:%d/api/coding/paas/v4" % self.server.server_address[1]

    def reply(self, prompt):
        m = re.match(r"You are competitor (a\d+) in an arena of \d+\.", prompt.strip())
        if m and " in round " not in prompt:
            return ("## Decision\nImplement the plan for %s.\n%s\n## Architecture\n"
                    "Use the existing pool.\n## Assumptions\nnone unverified\n"
                    "## Out of scope\nNothing else.\n## Requirements check\n%s\n"
                    % (m.group(1), "", self.atom))
        if "Right now your job is to attack" in prompt:
            if self.fail_first_attack and self.attack_failures == 0:
                self.attack_failures += 1
                return ""
            return "ATTACK 1 [MAJOR] gap\nWhere: Decision\nProblem: missing detail\n"
        if "Now you defend it and revise it" in prompt:
            return ("=== DEFENSE ===\nATTACK 1: CONCEDE. added the detail\n"
                    "=== SOLUTION ===\n## Decision\nRevised plan that covers %s.\n"
                    "## Architecture\nPool.\n## Assumptions\nnone unverified\n"
                    "## Out of scope\nNothing else.\n## Requirements check\n%s\n"
                    % (self.atom, self.atom))
        if "You are the judge of match" in prompt:
            if self.fail_judges:
                return "not a verdict"
            ids = re.findall(r"(?m)^Solution (a\d+)", prompt)
            a, b = ids[0], ids[1]
            return json.dumps({
                "match": "m",
                "scores": {
                    a: {"correctness": 8, "completeness": 8, "specificity": 8,
                        "robustness": 8, "clarity": 8, "fatal": False},
                    b: {"correctness": 7, "completeness": 7, "specificity": 7,
                        "robustness": 7, "clarity": 7, "fatal": False},
                },
                "winner": a,
                "reason": "more complete",
                "survived": ["tightened the architecture"],
                "standing": {a: [], b: ["missing detail"]},
            })
        return "unexpected prompt: " + prompt[:80]

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def _env(home, base):
    return {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": home,
        "ZAI_API_KEY": "z" * 20,
        "ZAI_BASE_URL": base,
        "GLM_FLASH": "glm",
        "PYTHONDONTWRITEBYTECODE": "1",
    }


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="arena-run-")
        self.home = os.path.join(self.tmp, "home")
        os.makedirs(self.home)
        self.task = os.path.join(self.tmp, "task.md")
        with open(self.task, "w", encoding="utf-8") as fh:
            fh.write("Design the pool cache. MUST include must ship.\n")
        self.mod = _load_runner()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _run(self, fake, agents=4, directory=None, wave=None):
        env = _env(self.home, fake.base)
        buf, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
            with mock.patch.dict(os.environ, env, clear=True):
                rc, state = self.mod.run_arena(
                    directory or os.path.join(self.tmp, "arena"),
                    task_file=self.task, agents=agents, seed=7,
                    wave=wave or agents)
        return rc, state, buf.getvalue() + err.getvalue()

    def test_four_opponents_run_parallel_in_one_bracket(self):
        fake = FakeArena(delay=0.03)
        self.addCleanup(fake.close)
        rc, state, out = self._run(fake, agents=4)
        self.assertEqual(rc, 0, out)
        self.assertTrue(state["champion"])
        self.assertEqual(len(state["rounds"]), 2)
        self.assertEqual(len(fake.calls), 19)  # 4 spawn + 10 + 5
        self.assertGreaterEqual(fake.peak, 2, "jobs must run concurrently")
        self.assertLessEqual(fake.peak, 8, "provider concurrency cap is 8")
        self.assertIn("ARENA DONE champion=", out)
        # Every competitor received the same task verbatim and one card line.
        spawn = [c for c in fake.calls
                 if c.startswith("You are competitor ") and " in round " not in c]
        self.assertEqual(len(spawn), 4)
        for prompt in spawn:
            self.assertIn("Design the pool cache. MUST include must ship.", prompt)
            self.assertIn("=== YOUR STRATEGY CARD ===", prompt)

    def test_a_failed_attack_is_retried_once(self):
        fake = FakeArena(fail_first_attack=True)
        self.addCleanup(fake.close)
        rc, state, out = self._run(fake, agents=2)
        self.assertEqual(rc, 0, out)
        self.assertEqual(fake.attack_failures, 1)
        self.assertEqual(len(fake.calls), 8)  # 7 bracket calls + 1 retry
        self.assertTrue(state["champion"])

    def test_a_failing_judge_stops_the_run_without_a_winner(self):
        fake = FakeArena(fail_judges=True)
        self.addCleanup(fake.close)
        rc, state, out = self._run(fake, agents=2)
        self.assertEqual(rc, 1, out)
        self.assertFalse(state.get("champion"))
        self.assertIn("ARENA FAILED", out)
        # 3 judge attempts, never a fabricated winner.
        judge_calls = [c for c in fake.calls if "You are the judge" in c]
        self.assertEqual(len(judge_calls), 3)

    def test_no_api_key_reports_the_agent_lane_fallback(self):
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
               "HOME": self.home, "GLM_FLASH": "glm"}
        buf = io.StringIO()
        old = sys.stdout
        sys.stdout = buf
        try:
            with mock.patch.dict(os.environ, env, clear=True):
                rc, state = self.mod.run_arena(
                    os.path.join(self.tmp, "arena-nokey"), task_file=self.task,
                    agents=4, seed=1, wave=4)
        finally:
            sys.stdout = old
        self.assertEqual(rc, 3)
        self.assertIn("ARENA-NO-KEY", buf.getvalue())
        self.assertTrue(state and state["agents_n"] == 4)


class WrapperTests(unittest.TestCase):
    def setUp(self):
        self.repo = tempfile.mkdtemp(prefix="arena-wrap-")
        self.home = os.path.join(self.repo, "home")
        os.makedirs(self.home)
        drafts = os.path.join(self.repo, ".brainstorm", "drafts")
        os.makedirs(drafts)
        with open(os.path.join(drafts, "request.txt"), "w", encoding="utf-8") as fh:
            fh.write("Add a pool cache. MUST must ship with tests.\n")
        with open(os.path.join(drafts, "context.txt"), "w", encoding="utf-8") as fh:
            fh.write("git: root=%s branch=main\n" % self.repo)
        with open(os.path.join(drafts, "ledger.json"), "w", encoding="utf-8") as fh:
            json.dump({"atoms": ["must ship"],
                       "facts": [{"id": "F-1", "status": "OK",
                                  "text": "src/app.py:1 pool exists"}]}, fh)

    def tearDown(self):
        shutil.rmtree(self.repo, ignore_errors=True)

    def _cli(self, script, args, env=None):
        proc = subprocess.run(
            [sys.executable, script] + args, cwd=self.repo, env=env,
            capture_output=True, text=True, timeout=120)
        return proc.returncode, proc.stdout + proc.stderr

    def test_prepare_builds_the_task_and_initializes_a_small_arena(self):
        rc, out = self._cli(BRAIN_ARENA, ["prepare", "--agents", "9", "--seed", "3"],
                            env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        self.assertEqual(rc, 0, out)
        self.assertIn("ARENA READY", out)
        self.assertIn("agents=7", out)  # clamped under 8
        with open(os.path.join(self.repo, ".brainstorm", "drafts",
                               "arena-task.md"), encoding="utf-8") as fh:
            task = fh.read()
        self.assertIn("Add a pool cache.", task)
        self.assertIn("- must ship", task)
        self.assertIn("F-1 [OK] src/app.py:1 pool exists", task)
        self.assertIn("git: root=", task)
        with open(os.path.join(self.repo, ".brainstorm", "drafts",
                               "arena", "arena.json"), encoding="utf-8") as fh:
            state = json.load(fh)
        self.assertEqual((state["agents_n"], state["wave"]), (7, 7))

    def test_prepare_extracts_atoms_when_the_ledger_has_none(self):
        with open(os.path.join(self.repo, ".brainstorm", "drafts", "request.txt"),
                  "w", encoding="utf-8") as fh:
            fh.write('Add a pool cache for the "must ship" flow.\n')
        with open(os.path.join(self.repo, ".brainstorm", "drafts", "ledger.json"),
                  "w", encoding="utf-8") as fh:
            json.dump({"facts": []}, fh)
        rc, out = self._cli(BRAIN_ARENA, ["prepare", "--agents", "2", "--seed", "2"],
                            env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        self.assertEqual(rc, 0, out)
        with open(os.path.join(self.repo, ".brainstorm", "drafts", "ledger.json"),
                  encoding="utf-8") as fh:
            ledger = json.load(fh)
        self.assertIn("must ship", ledger["atoms"])
        with open(os.path.join(self.repo, ".brainstorm", "drafts", "arena-task.md"),
                  encoding="utf-8") as fh:
            task = fh.read()
        self.assertIn("- must ship", task)

    def test_end_to_end_run_result_and_slow_chain(self):
        fake = FakeArena(atom="must ship")
        self.addCleanup(fake.close)
        env = _env(self.home, fake.base)
        env["ZCODE_SESSION_ID"] = "sess-arena"
        rc, out = self._cli(BRAIN_ARENA, ["prepare", "--agents", "2", "--seed", "4"], env=env)
        self.assertEqual(rc, 0, out)
        rc, out = self._cli(BRAIN_ARENA, ["run", "--dir", ".brainstorm/drafts/arena"], env=env)
        self.assertEqual(rc, 0, out)
        self.assertIn("ARENA champion=", out)
        self.assertIn("ARENA RESULT", out)
        with open(os.path.join(self.repo, ".brainstorm", "drafts",
                               "arena-result.json"), encoding="utf-8") as fh:
            cert = json.load(fh)
        self.assertTrue(cert["validated"])
        self.assertEqual(cert["agents"], 2)
        self.assertTrue(os.path.isfile(cert["solution"]))
        with open(cert["solution"], "rb") as fh:
            self.assertEqual(hashlib.sha256(fh.read()).hexdigest(), cert["sha256"])
        # A slow stamp plus the certificate makes the chain approve the champion.
        mode = os.path.join(self.repo, ".brainstorm", "drafts", "mode.json")
        with open(mode, "w", encoding="utf-8") as fh:
            json.dump({"mode": "slow", "ts": int(time.time()), "session": "sess-arena"}, fh)
        rc, out = self._cli(ASK, ["chain", "--ledger", ".brainstorm/drafts/ledger.json",
                                  "--arena", ".brainstorm/drafts/arena-result.json"],
                            env=env)
        self.assertEqual(rc, 0, out)
        self.assertIn("RESULT approve yes", out)
        with open(os.path.join(self.repo, ".brainstorm", "drafts", "chain.json"),
                  encoding="utf-8") as fh:
            chain = json.load(fh)
        self.assertEqual(chain["pick"], cert["champion"])
        self.assertEqual(chain["mode"], "slow")
        self.assertIs(chain["arena"], True)
        # A certificate for a different request is refused.
        with open(os.path.join(self.repo, ".brainstorm", "drafts", "request.txt"),
                  "a", encoding="utf-8") as fh:
            fh.write("\nchanged request\n")
        rc, out = self._cli(ASK, ["chain", "--ledger", ".brainstorm/drafts/ledger.json",
                                  "--arena", ".brainstorm/drafts/arena-result.json",
                                  "--chain", ".brainstorm/drafts/chain2.json"], env=env)
        self.assertEqual(rc, 2, out)
        self.assertIn("different request", out)

    def test_result_fails_when_the_champion_misses_a_must_requirement(self):
        fake = FakeArena(atom="something else")
        self.addCleanup(fake.close)
        env = _env(self.home, fake.base)
        rc, out = self._cli(BRAIN_ARENA, ["prepare", "--agents", "2", "--seed", "5"], env=env)
        self.assertEqual(rc, 0, out)
        rc, out = self._cli(BRAIN_ARENA, ["run", "--dir", ".brainstorm/drafts/arena"], env=env)
        self.assertEqual(rc, 1, out)
        self.assertIn("FAIL arena atoms", out)
        with open(os.path.join(self.repo, ".brainstorm", "drafts",
                               "arena-result.json"), encoding="utf-8") as fh:
            cert = json.load(fh)
        self.assertFalse(cert["validated"])
        self.assertEqual(cert["atoms_missing"], ["must ship"])

    def test_agent_lane_passthrough_delegates_to_bracket(self):
        rc, out = self._cli(BRAIN_ARENA, ["prepare", "--agents", "2", "--seed", "6"],
                            env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        self.assertEqual(rc, 0, out)
        rc, out = self._cli(BRAIN_ARENA, ["next", "--dir", ".brainstorm/drafts/arena"],
                            env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        self.assertEqual(rc, 0, out)
        self.assertIn("NEXT: spawn", out)
        rc, out = self._cli(BRAIN_ARENA, ["prompts", "spawn", "--dir",
                                          ".brainstorm/drafts/arena"],
                            env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        self.assertEqual(rc, 0, out)
        self.assertIn("wave 1", out)


if __name__ == "__main__":
    unittest.main()
