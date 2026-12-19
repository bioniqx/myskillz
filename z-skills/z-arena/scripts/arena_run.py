#!/usr/bin/env python3
"""Headless parallel runner for z-arena.

Runs the same single-elimination bracket as /arena (bracket.py owns the state
machine, prompts, templates and rubric) without Agent-tool waves: each phase
fans its briefs out to zai_client with at most 8 concurrent HTTP calls. Every
competitor still gets the exact same task and one strategy card.

  python3 scripts/arena_run.py run --task-file TASK [--dir DIR] [--agents N] [--seed S] [--wave W]

Exit codes: 0 champion chosen, 3 no API key (use the Agent lane instead),
1 runtime failure, 2 usage error. Stdlib only, Python 3.8+.
"""
import argparse
import json
import os
import random
import re
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_ROOT = os.path.dirname(HERE)
if SKILL_ROOT not in sys.path:
    sys.path.insert(0, SKILL_ROOT)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import bracket  # noqa: E402
import flash_pin  # noqa: E402
import zai_client  # noqa: E402

DEFAULT_AGENTS = 6
MAX_WORKERS = 8
DEFAULT_MODEL = "glm-5.3-flash"
DEFAULT_EFFORT = "high"
DEFAULT_MAX_TOKENS = 6000
DEFAULT_TIMEOUT = 900
SYSTEM = "You are a rigorous participant in a written design tournament. Follow the brief exactly."

HEADLESS_HEAD = (
    "\n\n=== HEADLESS OUTPUT CONTRACT ===\n"
    "You have no tools. Do not try to read or write files. Every file named in the "
    "brief above is reproduced verbatim below. Your reply is saved as the output file(s), "
    "so return only the content the brief asks for.\n")
HEADLESS_FORMAT = {
    "competitor": (
        "Reply with ONLY the complete solution text. No DONE line, no preamble, and no "
        "outer code fence around the whole answer.\n"),
    "attacker": (
        "Reply with ONLY the attacks in the format the brief shows (ATTACK 1 ...). No "
        "ATTACKED line. If you find no real attack, reply exactly: NO ATTACKS\n"),
    "defender": (
        "Reply with exactly these two sections and nothing else:\n"
        "=== DEFENSE ===\n<point-by-point defense, ATTACK 1: CONCEDE|REBUT...>\n"
        "=== SOLUTION ===\n<the complete revised solution, standalone>\n"),
    "judge": (
        "Reply with ONLY the JSON object specified above. No WINNER line, no markdown fences.\n"),
    "final": (
        "Reply with ONLY the JSON object specified above. No FINAL line, no markdown fences.\n"),
}


class ArenaRunError(Exception):
    pass


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def _write_atomic(path, text):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, path)


def _file_block(path):
    body = _read(path)
    if not body.strip():
        body = "(missing: NO OUTPUT)"
    return "\n--- FILE %s ---\n%s\n--- END FILE ---\n" % (path, body)


def _job_files(state, job):
    """Files named by the brief that the HTTP model cannot read itself."""
    d = state["dir"]
    agents = state["agents"]
    kind = job["kind"]
    if kind == "attacker":
        return [agents[job["agent"]]["solution"], agents[job["opponent"]]["solution"]]
    if kind == "defender":
        return [agents[job["agent"]]["solution"],
                bracket.attack_out(d, job["round"], job["match"], job["opponent"])]
    if kind == "judge":
        n, mid, a, b = job["round"], job["match"], job["a"], job["b"]
        return [
            os.path.join(d, "rubric.md"),
            bracket.revised_out(d, n, mid, a),
            bracket.revised_out(d, n, mid, b),
            bracket.attack_out(d, n, mid, b),
            bracket.attack_out(d, n, mid, a),
            bracket.defense_out(d, n, mid, a),
            bracket.defense_out(d, n, mid, b),
        ]
    if kind == "final":
        return [os.path.join(d, "rubric.md"),
                os.path.join(d, "final", "X.md"),
                os.path.join(d, "final", "Y.md")]
    return []


def headless_prompt(state, job):
    base = _read(job["prompt"])
    parts = [base, HEADLESS_HEAD]
    files = _job_files(state, job)
    if files:
        parts.append("\n=== REFERENCED FILES (verbatim) ===")
        parts.extend(_file_block(path) for path in files)
    parts.append("\n" + HEADLESS_FORMAT.get(job["kind"], "Follow the brief above.\n"))
    return "".join(parts)


def _strip_outer_fence(text):
    lines = text.strip().splitlines()
    if len(lines) >= 2 and lines[0].strip().startswith("```") and lines[-1].strip() == "```":
        return "\n".join(lines[1:-1]).strip()
    return text.strip()


def parse_reply(kind, text, job):
    """Return {output path: content}. Raise ValueError when the reply is unusable."""
    raw = _strip_outer_fence(text)
    if kind in ("competitor", "attacker"):
        if len(raw) < 2:
            raise ValueError("empty reply")
        return {job["outputs"][0]: raw + "\n"}
    if kind == "defender":
        m = re.search(
            r"(?ms)^\s*===\s*DEFENSE\s*===\s*\n(.*?)^\s*===\s*SOLUTION\s*===\s*\n(.*)$",
            text.strip())
        if not m:
            raise ValueError("missing === DEFENSE === / === SOLUTION === sections")
        defense, solution = m.group(1).strip(), m.group(2).strip()
        if len(defense) < 2 or len(solution) < 2:
            raise ValueError("empty defense or solution")
        return {job["outputs"][0]: defense + "\n", job["outputs"][1]: solution + "\n"}
    if kind in ("judge", "final"):
        verdict = bracket.extract_json(text)
        if not isinstance(verdict, dict) or not isinstance(verdict.get("scores"), dict):
            raise ValueError("reply is not a JSON verdict with scores")
        if kind == "judge":
            bracket.decide(verdict, job["a"], job["b"])
        else:
            bracket.decide(verdict, "x", "y")
        return {job["outputs"][0]: json.dumps(verdict, indent=1) + "\n"}
    raise ValueError("unknown job kind %r" % kind)


def run_job(client, model, effort, max_tokens, state, job):
    """Run one brief with its retries. Returns (ok, error)."""
    attempts = 3 if job["kind"] in ("judge", "final") else 2
    prompt = headless_prompt(state, job)
    last_err = ""
    for attempt in range(1, attempts + 1):
        body = prompt
        if last_err:
            body += ("\n\nYOUR PREVIOUS REPLY WAS REJECTED: %s\n"
                     "Reply again, following the HEADLESS OUTPUT CONTRACT exactly.\n" % last_err)
        try:
            text = client.call(model, effort, SYSTEM, body, max_tokens, retries=3)
        except zai_client.ApiError as exc:
            last_err = str(exc)
            continue
        try:
            outputs = parse_reply(job["kind"], text or "", job)
        except (ValueError, bracket.ArenaError) as exc:
            last_err = str(exc)
            continue
        for path, content in outputs.items():
            _write_atomic(path, content)
        return True, ""
    if job["kind"] in ("judge", "final"):
        return False, last_err
    for path in job["outputs"]:
        _write_atomic(path, "NO OUTPUT\n")
    return False, last_err


def _run_phase(state, phase, client, model, effort, max_tokens):
    jobs = bracket.phase_jobs(state, phase)
    left = bracket.missing_jobs(jobs)
    if not left:
        return
    bracket.write_prompts(state, phase)
    # write_prompts re-renders prompts for every job in the phase; reload the
    # missing subset after it so the final blind copies exist too.
    wave = max(1, int(state.get("wave") or 1))
    workers = max(1, min(MAX_WORKERS, wave, len(left)))
    print("ARENA phase %s: %d job(s), %d worker(s)" % (phase, len(left), workers), flush=True)
    fatal = []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(run_job, client, model, effort, max_tokens, state, job): job
                for job in left}
        for fut in as_completed(futs):
            job = futs[fut]
            try:
                ok, err = fut.result()
            except Exception as exc:  # never leave a worker failure silent
                ok, err = False, "worker error: %s" % exc
            if not ok:
                if job["kind"] in ("judge", "final"):
                    fatal.append((job, err))
                else:
                    print("WARN %s failed: %s" % (job["id"], err), file=sys.stderr, flush=True)
    if fatal:
        job, err = fatal[0]
        raise ArenaRunError("%s failed after retries: %s" % (job["id"], err))


def _init_state(directory, task_file, agents, seed, wave):
    data = bracket.load_strategies()
    if agents < 1 or agents > bracket.combo_count(data):
        raise ArenaRunError("--agents must be between 1 and %d" % bracket.combo_count(data))
    if wave < 1:
        raise ArenaRunError("--wave must be at least 1")
    task = _read(task_file or "").strip()
    if not task:
        raise ArenaRunError("the task file is missing or empty: %s" % task_file)
    if seed is None:
        seed = random.SystemRandom().randrange(1, 1000000)
    default_dir = not directory
    d = os.path.abspath(directory or os.path.join(
        bracket.ROOT, "run-%s-s%s" % (time.strftime("%Y%m%d-%H%M%S"), seed)))
    if os.path.exists(os.path.join(d, bracket.STATE_FILE)):
        raise ArenaRunError("%s already has an arena in it" % d)
    os.makedirs(d, exist_ok=True)
    _write_atomic(os.path.join(d, "task.md"), task + "\n")
    shutil.copyfile(bracket.RUBRIC_PATH, os.path.join(d, "rubric.md"))
    state = bracket.new_state(agents, seed, data, d, wave=wave, has_baseline=False)
    bracket.save_state(state)
    if default_dir:
        os.makedirs(bracket.ROOT, exist_ok=True)
        with open(os.path.join(bracket.ROOT, bracket.LATEST), "w", encoding="utf-8") as fh:
            fh.write(d + "\n")
    return state


def _state_from(directory):
    d = os.path.abspath(directory)
    path = os.path.join(d, bracket.STATE_FILE)
    if not os.path.isfile(path):
        raise ArenaRunError("no %s in %s (init or run --task-file first)" % (bracket.STATE_FILE, d))
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def arena_config():
    model = flash_pin.resolve_http_model(os.environ.get("ARENA_MODEL", DEFAULT_MODEL))
    effort = os.environ.get("ARENA_EFFORT", DEFAULT_EFFORT)
    if effort not in zai_client.EFFORTS:
        effort = DEFAULT_EFFORT
    try:
        max_tokens = int(os.environ.get("ARENA_MAX_TOKENS", DEFAULT_MAX_TOKENS))
    except ValueError:
        max_tokens = DEFAULT_MAX_TOKENS
    return model, effort, max(256, max_tokens)


def run_arena(directory, task_file=None, agents=DEFAULT_AGENTS, seed=None, wave=None):
    """Run an existing arena, or initialize one from task_file. Returns (rc, state|None)."""
    try:
        if directory and os.path.isfile(os.path.join(os.path.abspath(directory), bracket.STATE_FILE)):
            state = _state_from(directory)
        else:
            if not task_file:
                raise ArenaRunError("pass --dir of an initialized arena or --task-file")
            state = _init_state(directory, task_file, agents, seed, wave or agents)
    except ArenaRunError as exc:
        print("ARENA FAILED %s" % exc, file=sys.stderr)
        return 1, None
    key, _source = zai_client.find_key()
    if not key:
        print("ARENA-NO-KEY: no API key found (provider %s); use the Agent lane with the "
              "z-arena skill, or set ZAI_API_KEY / DEEPSEEK_API_KEY."
              % flash_pin.http_provider(), flush=True)
        return 3, state
    base = zai_client.find_base()
    route = zai_client.route_of(base)
    model, effort, max_tokens = arena_config()
    wave = max(1, int(state.get("wave") or agents or DEFAULT_AGENTS))
    client = zai_client.Client(key, base=base, route=route,
                               gate=zai_client.Gate(min(MAX_WORKERS, wave)),
                               timeout=DEFAULT_TIMEOUT)
    t0 = time.time()
    collect_bad = 0
    try:
        while True:
            phase, left, _jobs = bracket.next_action(state)
            if phase == "done":
                break
            if phase == "collect":
                results = bracket.collect(state)
                bracket.save_state(state)
                bad = [r for r in results if r[1] != "recorded"]
                if bad:
                    collect_bad += 1
                    if collect_bad > 3:
                        raise ArenaRunError("collect kept failing: %s"
                                            % "; ".join("%s %s" % (r[0], r[1]) for r in bad))
                else:
                    collect_bad = 0
                continue
            if phase == "advance":
                bracket.advance(state)
                bracket.save_state(state)
                continue
            if phase in bracket.PHASES:
                _run_phase(state, phase, client, model, effort, max_tokens)
                bracket.save_state(state)
                continue
            raise ArenaRunError("unexpected bracket phase %r" % phase)
    except (ArenaRunError, bracket.ArenaError, zai_client.ApiError) as exc:
        print("ARENA FAILED %s" % exc, file=sys.stderr)
        return 1, state
    rep = bracket.winner_report(state)
    if not rep:
        print("ARENA FAILED no champion after bracket", file=sys.stderr)
        return 1, state
    st = client.stats()
    print("ARENA DONE champion=%s rounds=%d agents=%d elapsed=%.0fs tokens=%d/%d"
          % (rep["champion"], rep["rounds"], rep["agents"], time.time() - t0,
             st.get("in_tok", 0), st.get("out_tok", 0)), flush=True)
    print("SOLUTION %s" % rep["solution"], flush=True)
    return 0, state


def build_parser():
    p = argparse.ArgumentParser(prog="arena_run.py", description="Headless parallel z-arena runner.")
    sub = p.add_subparsers(dest="cmd")
    sub.required = True
    r = sub.add_parser("run", help="run (or resume) the bracket with HTTP completions")
    r.add_argument("--task-file", help="the task every competitor receives")
    r.add_argument("--dir", help="an initialized arena directory (or a new one with --task-file)")
    r.add_argument("--agents", type=int, default=DEFAULT_AGENTS, help="competitors (default %d)"
                   % DEFAULT_AGENTS)
    r.add_argument("--seed", type=int)
    r.add_argument("--wave", type=int, help="max concurrent jobs (default: agents, capped at 8)")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.cmd == "run":
        rc, _state = run_arena(args.dir, args.task_file, args.agents, args.seed, args.wave)
        return rc
    return 2


if __name__ == "__main__":
    sys.exit(main())
