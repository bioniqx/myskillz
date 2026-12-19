#!/usr/bin/env python3
"""z-brainstorming SLOW stage: run the z-arena check on the decision.

SLOW has one decision gate: a small z-arena tournament (2-7 opponents, default
6) checks the idea before the chain approves it. This script is the only entry
point the skill calls:

  prepare  build .brainstorm/drafts/arena-task.md from request + ledger +
           context, initialize a fresh arena, print its dir and size.
  run      execute (or resume) that arena through z-arena's headless parallel
           runner; on success write the arena-result.json certificate.
  result   verify the champion and write the certificate from the bracket state
           (also used after the Agent-lane fallback).
  next|prompts|check|pairings|collect|advance|status|winner|card
           bracket.py passthrough with the run dir's default, for the Agent
           fallback when no API key is available.

Stdlib only, Python 3.8+.
"""
import argparse
import hashlib
import importlib.util
import json
import os
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL_DIR = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
DRAFT = Path(".brainstorm/drafts")
DEFAULT_DIR = DRAFT / "arena"
DEFAULT_TASK = DRAFT / "arena-task.md"
DEFAULT_RESULT = DRAFT / "arena-result.json"
DEFAULT_REQUEST = DRAFT / "request.txt"
DEFAULT_LEDGER = DRAFT / "ledger.json"
DEFAULT_CONTEXT = DRAFT / "context.txt"
MIN_AGENTS = 2
DEFAULT_AGENTS = 6
MAX_AGENTS = 7


class ArenaSetupError(Exception):
    pass


def arena_root():
    candidates = [
        SKILL_DIR.parent / "z-arena",
        Path.home() / ".zcode" / "skills" / "z-arena",
        Path.cwd() / ".zcode" / "skills" / "z-arena",
        Path.home() / ".agents" / "skills" / "z-arena",
        Path.cwd() / ".agents" / "skills" / "z-arena",
    ]
    for path in candidates:
        if (path / "bracket.py").is_file():
            return path
    raise ArenaSetupError("z-arena is not installed next to z-brainstorming; "
                          "run sh install-zcode.sh or install z-arena")


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    if spec is None or spec.loader is None:
        raise ArenaSetupError("cannot load %s" % path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_bracket():
    root = arena_root()
    return root, _load("z_arena_bracket_for_brainstorm", root / "bracket.py")


def load_runner(root):
    scripts = root / "scripts"
    for path in (scripts, root):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))
    return _load("z_arena_runner_for_brainstorm", scripts / "arena_run.py")


def clamp_agents(value):
    n = DEFAULT_AGENTS if value is None else int(value)
    return max(MIN_AGENTS, min(MAX_AGENTS, n))


def _read_text(path):
    try:
        return Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise ArenaSetupError("cannot read %s (%s)" % (path, exc))


def _load_ledger(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("not a JSON object")
    except (OSError, ValueError):
        return {"facts": [], "atoms": []}
    return data


def _task_markdown(request, atoms, facts, context):
    lines = [
        "You are solving one design decision for a software task under a strict SLOW workflow.",
        "The winning solution is the decision that will be implemented: make it complete, "
        "concrete and directly usable.",
        "",
        "=== USER REQUEST (verbatim) ===",
        request.strip(),
        "=== END USER REQUEST ===",
        "",
        "=== MUST REQUIREMENTS (verbatim; quote and satisfy every one) ===",
    ]
    if atoms:
        lines.extend("- %s" % atom for atom in atoms)
    else:
        lines.append("- none stated")
    lines.extend(["", "=== VERIFIED FACTS (use only these; cite F-id when a claim depends on one) ==="])
    if facts:
        for fact in facts:
            fid = fact.get("id") or "F-?"
            status = fact.get("status") or "?"
            text = (fact.get("text") or "").strip()
            lines.append("- %s [%s] %s" % (fid, status, text))
    else:
        lines.append("- none; decide from the request and repo context only")
    lines.extend([
        "=== END VERIFIED FACTS ===",
        "",
        "=== REPO CONTEXT (live, read-only) ===",
        (context or "not provided").strip(),
        "=== END REPO CONTEXT ===",
        "",
        "=== REQUIRED OUTPUT ===",
        "Return a complete Markdown design decision with these headings, in this order:",
        "## Decision",
        "One sentence: what we will do and why it wins.",
        "## Architecture",
        "Components, boundaries, and existing files (cite paths from VERIFIED FACTS or REPO CONTEXT).",
        "## Components",
        "Each unit: purpose, interface, dependencies.",
        "## Data flow",
        "## Error handling",
        "## Testing",
        "What proves it works, at which level, with exact commands when known.",
        "## Evidence",
        "2-7 lines `claim - [source](url) (YYYY-MM-DD)` copied only from VERIFIED FACTS. If none: `none`.",
        "## Assumptions",
        "Every open point decided; label any unproven assumption `unverified`.",
        "## Out of scope",
        "One line: what this design deliberately will not do.",
        "## Requirements check",
        "List every MUST REQUIREMENT verbatim with where the design meets it. If none, write `none`.",
        "",
        "Rules:",
        "1. Decide every open point yourself. You cannot ask the user, and you have no tools; "
        "everything you need is above.",
        "2. Never invent a file path, line number, URL, date, version or quote not present above. "
        "Put anything uncheckable under Assumptions and label it unverified.",
        "3. Prefer the smallest complete design that satisfies every MUST REQUIREMENT without "
        "unrequested features.",
        "4. The judge scores correctness, completeness, specificity, robustness and clarity "
        "against the user request.",
    ])
    return "\n".join(lines) + "\n"


def prepare(args):
    root, bracket = load_bracket()
    agents = clamp_agents(args.agents)
    task_path = Path(args.task)
    out_dir = Path(args.dir)
    if (out_dir / "arena.json").is_file():
        print("ARENA FAILED %s already has an arena; pass a fresh --dir" % out_dir)
        return 2
    try:
        request = _read_text(args.request)
        if not request.strip():
            raise ArenaSetupError("request file is empty: %s" % args.request)
        ledger = _load_ledger(args.ledger)
        context = ""
        if Path(args.context).is_file():
            context = Path(args.context).read_text(encoding="utf-8")
        atoms = [str(a) for a in (ledger.get("atoms") or []) if str(a).strip()]
        if not atoms:
            import decide
            atoms = [str(a) for a in decide.extract_atoms(request) if str(a).strip()]
            if atoms:
                ledger["atoms"] = atoms
                decide.save_ledger(args.ledger, ledger)
        facts = [f for f in (ledger.get("facts") or []) if isinstance(f, dict)]
        task = _task_markdown(request, atoms, facts, context)
        task_path.parent.mkdir(parents=True, exist_ok=True)
        task_path.parent.joinpath(task_path.name + ".tmp").write_text(task, encoding="utf-8")
        os.replace(str(task_path.parent / (task_path.name + ".tmp")), str(task_path))
        data = bracket.load_strategies()
        if agents > bracket.combo_count(data):
            agents = bracket.combo_count(data)
        wave = agents
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "task.md").write_text(task.strip() + "\n", encoding="utf-8")
        (out_dir / "atoms.json").write_text(json.dumps(atoms, indent=1) + "\n",
                                            encoding="utf-8")
        (out_dir / "request.sha256").write_text(
            hashlib.sha256(request.encode("utf-8")).hexdigest() + "\n", encoding="utf-8")
        shutil.copyfile(bracket.RUBRIC_PATH, str(out_dir / "rubric.md"))
        import random
        seed = args.seed if args.seed is not None else random.SystemRandom().randrange(1, 1000000)
        state = bracket.new_state(agents, seed, data, str(out_dir.resolve()),
                                  wave=wave, has_baseline=False)
        bracket.save_state(state)
        stale = Path(args.result)
        if stale.is_file():
            stale.unlink()
        totals = bracket.plan_totals(agents, wave)
    except ArenaSetupError as exc:
        print("ARENA FAILED %s" % exc, file=sys.stderr)
        return 2
    print("ARENA READY dir=%s agents=%d wave=%d rounds=%d calls=%d task=%s"
          % (out_dir, agents, wave, totals["rounds"], totals["calls"], task_path))
    print("NEXT: run python3 %s run --dir %s in the background; if it prints "
          "ARENA-NO-KEY, follow arena-slow.md Agent lane (agents=%d, wave=%d)."
          % (Path(__file__).resolve(), out_dir, agents, wave))
    return 0


def _solution_path(text):
    return str(Path(text).resolve())


def write_certificate(out_dir, result_path, ledger_path, root=None, bracket=None):
    if bracket is None:
        _root, bracket = load_bracket()
    out_dir = Path(out_dir)
    try:
        with (out_dir / "arena.json").open(encoding="utf-8") as fh:
            state = json.load(fh)
    except (OSError, ValueError) as exc:
        print("FAIL arena - cannot read %s/arena.json (%s)" % (out_dir, exc))
        return 1
    rep = bracket.winner_report(state) if state.get("champion") else None
    if not rep:
        print("FAIL arena - no champion yet; finish the bracket, then run result")
        return 1
    solution = Path(rep["solution"])
    if not solution.is_file() or not solution.read_text(encoding="utf-8", errors="replace").strip():
        print("FAIL arena - champion solution is missing or empty: %s" % solution)
        return 1
    text = solution.read_text(encoding="utf-8", errors="replace")
    ledger = _load_ledger(ledger_path)
    atoms = [str(a) for a in (ledger.get("atoms") or []) if str(a).strip()]
    stored_atoms = out_dir / "atoms.json"
    if not atoms and stored_atoms.is_file():
        try:
            loaded = json.loads(stored_atoms.read_text(encoding="utf-8") or "[]")
            atoms = [str(a) for a in loaded if str(a).strip()]
        except (OSError, ValueError):
            atoms = []
    missing = [atom for atom in atoms if atom not in text]
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    try:
        request_sha = (out_dir / "request.sha256").read_text(encoding="utf-8").strip()
    except OSError:
        request_sha = ""
    body = {
        "source": "z-arena",
        "validated": not missing,
        "champion": rep["champion"],
        "solution": _solution_path(str(solution)),
        "sha256": digest,
        "agents": rep["agents"],
        "rounds": rep["rounds"],
        "matches_won": rep["matches_won"],
        "survived": list(rep.get("attacks_survived") or [])[:10],
        "atoms_checked": len(atoms),
        "atoms_missing": missing,
        "request_sha256": request_sha,
        "ts": int(time.time()),
    }
    result_path = Path(result_path)
    result_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = result_path.parent / (result_path.name + ".tmp")
    tmp.write_text(json.dumps(body, indent=1) + "\n", encoding="utf-8")
    os.replace(str(tmp), str(result_path))
    print("ARENA champion=%s rounds=%d agents=%d matches=%d"
          % (rep["champion"], rep["rounds"], rep["agents"], rep["matches_won"]))
    print("SOLUTION %s" % solution)
    print("ARENA RESULT %s" % result_path)
    if missing:
        print("FAIL arena atoms - champion misses %d MUST requirement(s): %s"
              % (len(missing), "; ".join(missing[:5])))
        print("NEXT: re-run the arena with a clearer task in a new --dir after "
              "prepare, then result again. Do not ask the user.")
        return 1
    return 0


def result(args):
    _root, bracket = load_bracket()
    return write_certificate(args.dir, args.result, args.ledger, bracket=bracket)


def run(args):
    root, bracket = load_bracket()
    out_dir = Path(args.dir)
    if not (out_dir / "arena.json").is_file():
        print("ARENA FAILED %s has no arena; run arena.py prepare first" % out_dir)
        return 2
    runner = load_runner(root)
    rc, _state = runner.run_arena(str(out_dir), task_file=None)
    if rc == 3:
        print("ARENA-NO-KEY: use the z-arena Agent lane via this script's "
              "next/prompts/collect/advance commands, then run result.")
        return 3
    if rc != 0:
        return rc
    return write_certificate(out_dir, args.result, args.ledger, bracket=bracket)


def _delegate(argv, out_dir):
    _root, bracket = load_bracket()
    args = list(argv)
    if out_dir:
        args += ["--dir", str(out_dir)]
    return bracket.main(args)


def build_parser():
    p = argparse.ArgumentParser(prog="arena.py")
    sub = p.add_subparsers(dest="cmd")
    sub.required = True

    q = sub.add_parser("prepare")
    q.add_argument("--dir", default=str(DEFAULT_DIR))
    q.add_argument("--task", default=str(DEFAULT_TASK))
    q.add_argument("--request", default=str(DEFAULT_REQUEST))
    q.add_argument("--ledger", default=str(DEFAULT_LEDGER))
    q.add_argument("--context", default=str(DEFAULT_CONTEXT))
    q.add_argument("--agents", type=int, default=None)
    q.add_argument("--seed", type=int)
    q.add_argument("--result", default=str(DEFAULT_RESULT))
    q.set_defaults(fn=prepare)

    q = sub.add_parser("run")
    q.add_argument("--dir", default=str(DEFAULT_DIR))
    q.add_argument("--result", default=str(DEFAULT_RESULT))
    q.add_argument("--ledger", default=str(DEFAULT_LEDGER))
    q.set_defaults(fn=run)

    q = sub.add_parser("result")
    q.add_argument("--dir", default=str(DEFAULT_DIR))
    q.add_argument("--result", default=str(DEFAULT_RESULT))
    q.add_argument("--ledger", default=str(DEFAULT_LEDGER))
    q.set_defaults(fn=result)

    def passthrough(name, *positional, json_flag=False):
        q = sub.add_parser(name)
        for item in positional:
            if item == "phase":
                q.add_argument("phase", choices=("spawn", "attack", "defend", "judge", "final"))
            elif item == "agent_id":
                q.add_argument("agent_id")
            elif item == "match_id":
                q.add_argument("match_id")
            elif item == "winner_id":
                q.add_argument("winner_id")
        q.add_argument("--dir", default=str(DEFAULT_DIR))
        if json_flag:
            q.add_argument("--json", action="store_true")
        q.add_argument("rest", nargs=argparse.REMAINDER)
        q.set_defaults(fn=None, name=name)

    passthrough("next")
    passthrough("prompts", "phase")
    passthrough("check", "phase")
    passthrough("pairings", json_flag=True)
    passthrough("collect")
    passthrough("advance")
    passthrough("status", json_flag=True)
    passthrough("winner", json_flag=True)
    passthrough("card", "agent_id")
    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "fn", None) is not None:
        return args.fn(args)
    argv2 = [args.name]
    for key in ("phase", "agent_id"):
        if getattr(args, key, None):
            argv2.append(getattr(args, key))
    if getattr(args, "json", False):
        argv2.append("--json")
    argv2.extend([x for x in (args.rest or []) if x != "--"])
    return _delegate(argv2, args.dir)


if __name__ == "__main__":
    sys.exit(main())
