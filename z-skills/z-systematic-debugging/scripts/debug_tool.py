#!/usr/bin/env python3
"""debug_tool.py - one call per debugging phase, parallelism outside the model turn.

Subcommands
  probe       whole evidence phase in ONE call (snapshot + frames + grep + repro + triage)
  run         N shell commands in parallel, capped output, exit codes kept
  experiment  N hypotheses tested control-vs-treatment in isolated worktrees (up to 64)
  scan        N judgment workers fanned out to the model API directly (at most 8 at once)
  close       accept a root cause only from experiment records (experiments.json)
  doctor      environment / key / harness check
  setup       print the ZCode config block

Stdlib only. Python 3.8+. Every subcommand supports -h.
"""

import argparse
import concurrent.futures as cf
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
SKILL = SCRIPTS.parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
import flash_pin
import zai_client
import handoff
WORKER_AGENT = "z-debug-worker"
MAXJ = 64  # local CPU jobs (run/probe/experiment)
MAX_API = 8  # concurrent model/API calls inside this process
AGENT_LANES = handoff.FAST_AGENT_CAP  # subagent wave when no stamp; OC_MAX_LANES overrides, ceiling SLOW_AGENT_CAP
BASH = shutil.which("bash") or "/bin/sh"
try:  # survive `| head`
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)
except (AttributeError, ValueError, OSError):
    pass

# ---------------------------------------------------------------- shell utils


def cpus():
    try:
        return os.cpu_count() or 4
    except Exception:
        return 4


def agent_lanes():
    """Subagent wave: OC_MAX_LANES, else the mode cap. 0 gives 1. Ceiling is SLOW_AGENT_CAP, not the API cap."""
    v = os.environ.get("OC_MAX_LANES", "").strip()
    ceiling = handoff.SLOW_AGENT_CAP
    if v.isdigit():
        return max(1, min(ceiling, int(v)))
    cap, _stall = handoff.lane_policy(handoff.read_mode_stamp())
    return cap


def clamp(j, default, cap=MAXJ):
    """Parse a -j value. 0, negative or unparseable means `default`."""
    try:
        j = int(j)
    except (TypeError, ValueError):
        j = default
    if j <= 0:
        j = default
    return max(1, min(cap, int(j)))


def sh(cmd, cwd=None, timeout=None, env=None):
    """Run a shell command. Returns (rc, combined output)."""
    e = dict(os.environ)
    if env:
        e.update({k: str(v) for k, v in env.items()})
    try:
        p = subprocess.run(cmd, shell=True, cwd=cwd, env=e, timeout=timeout,
                           executable=BASH, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        return p.returncode, p.stdout.decode("utf-8", "replace")
    except subprocess.TimeoutExpired as ex:
        out = ex.stdout.decode("utf-8", "replace") if ex.stdout else ""
        return 124, out + "\n[timed out after %ss]" % timeout
    except Exception as ex:  # pragma: no cover
        return 127, "[failed to run: %s]" % ex


def tail(text, n):
    lines = text.rstrip("\n").split("\n")
    if len(lines) <= n:
        return "\n".join(lines)
    return "[... %d lines cut ...]\n" % (len(lines) - n) + "\n".join(lines[-n:])


def head(text, n):
    lines = text.rstrip("\n").split("\n")
    if len(lines) <= n:
        return "\n".join(lines)
    return "\n".join(lines[:n]) + "\n[... %d more lines ...]" % (len(lines) - n)


def repo_root(d="."):
    rc, out = sh("git rev-parse --show-toplevel", cwd=d)
    return out.strip() if rc == 0 and out.strip() else None


def stamp_mode(root):
    """First field of <root>/.claude/dev-team/mode: fast, slow, or empty."""
    try:
        with open(os.path.join(root, ".claude", "dev-team", "mode"), encoding="utf-8") as fh:
            first = fh.readline().split()
    except OSError:
        return ""
    return first[0] if first else ""


def pmap(fn, items, j):
    """Ordered parallel map."""
    if not items:
        return []
    with cf.ThreadPoolExecutor(max_workers=clamp(j, 8)) as ex:
        return list(ex.map(fn, items))


# ------------------------------------------------------------ error parsing

FRAME_RES = [
    # /path/file.ts:12:3  |  path/file.py:12  |  at fn (path/file.js:12:3)
    re.compile(r'(?:^|[\s(\'"@])((?:[A-Za-z]:)?[./\w@+-]*[\w+-]+\.[A-Za-z]{1,6}):(\d+)(?::(\d+))?'),
    # python:  File "path/x.py", line 12
    re.compile(r'File "([^"]+)", line (\d+)'),
    # msbuild / C#:  path\file.cs(12,3)
    re.compile(r'((?:[A-Za-z]:)?[\\/\w.+-]+\.[A-Za-z]{1,6})\((\d+),\d+\)'),
    # java:  at com.x.Y(File.java:12)
    re.compile(r'\(([\w$.+-]+\.(?:java|kt|scala|groovy)):(\d+)\)'),
]

SKIP_FRAME = re.compile(
    r'node_modules|site-packages|/dist/|/build/|\.min\.|internal/|<anonymous>|'
    r'/usr/lib|/usr/local/lib|runtime/|vendor/|\.pyenv|/go/pkg/|target/z-debug/deps')

SYMBOL_RES = [
    re.compile(r"Property '([\w$]+)' does not exist"),
    re.compile(r"Cannot find name '([\w$]+)'"),
    re.compile(r"Cannot find module '([^']+)'"),
    re.compile(r"NameError: name '([\w]+)'"),
    re.compile(r"AttributeError: .*has no attribute '([\w]+)'"),
    re.compile(r"ImportError: cannot import name '([\w]+)'"),
    re.compile(r"ModuleNotFoundError: No module named '([^']+)'"),
    re.compile(r"undefined: ([\w.]+)"),
    re.compile(r"'([\w$]+)' is not defined"),
    re.compile(r"([\w$]+) is not a function"),
    re.compile(r"cannot find symbol\s+symbol:\s+\w+ ([\w$]+)"),
    re.compile(r"unresolved reference: ?'?([\w$]+)"),
    re.compile(r"no field or method `([\w$]+)`"),
    re.compile(r"reading '([\w$]+)'"),
    re.compile(r"KeyError: '([^']+)'"),
    re.compile(r"key not found: ?\"?([\w$.-]+)"),
    re.compile(r"no attribute '([\w]+)'"),
    re.compile(r"has no field or method [`'\"]([\w$]+)"),
    re.compile(r"column [\"']?([\w$]+)[\"']? does not exist"),
    re.compile(r"AssertionError: ([\w$ ]{4,40})$", re.M),
]

# deterministic-and-local: the cause is fully visible at the named line
COMPILE_RE = re.compile(
    r'\bTS\d{3,5}\b|SyntaxError|IndentationError|ImportError|ModuleNotFoundError|'
    r'cannot find (?:module|name|symbol)|is not defined|NameError|^undefined: |'
    r'does not exist on type|error\[E\d+\]|unexpected token|unresolved reference|'
    r'expected .{0,30}(?:found|but got)|Parse error|no such file or directory|'
    r'declared and not used|missing return|cannot use .* as .* value|'
    r'Module .* has no exported member|Expected \d+ arguments', re.I | re.M)

# the bad value was created elsewhere -> never FAST
NULLISH_RE = re.compile(
    r"Cannot read propert(?:y|ies)|of undefined|of null|NoneType|nil pointer|"
    r"NullPointerException|unwrap\(\) on an? `None`|index out of range|"
    r"KeyError|IndexError|undefined is not|null is not|segmentation fault|"
    r"Maximum call stack|out of memory|ECONNREFUSED|ETIMEDOUT|deadlock", re.I)

SWARM_RE = re.compile(
    r"flak|intermittent|sometimes|randomly|\brace\b|\braces\b|\bracy\b|timeout|timed out|hangs?\b|"
    r"only in CI|passes locally|slow|performance|regress|worked before|"
    r"used to work|non-?deterministic|multi-?component|multiple (?:components|services|layers)|"
    r"(?:many|several) (?:plausible |possible )?causes|culprit unknown|unknown culprit", re.I)


def parse_frames(text, root, limit=8):
    """Return [(relpath, line)] for in-repo frames, in order, deduped."""
    rootp = Path(root) if root else Path.cwd()
    seen, out = set(), []
    for line in text.split("\n"):
        if SKIP_FRAME.search(line):
            continue
        for rx in FRAME_RES:
            for m in rx.finditer(line):
                raw, ln = m.group(1), m.group(2)
                cands = []
                p = Path(raw)
                if p.is_absolute():
                    cands.append(p)
                else:
                    cands += [rootp / raw, Path.cwd() / raw]
                hit = next((c for c in cands if c.is_file()), None)
                if hit is None and "/" not in raw and "\\" not in raw:
                    # bare filename (java/kotlin): locate it
                    rc, o = sh("git ls-files '*%s' 2>/dev/null | head -3" % raw, cwd=str(rootp))
                    for cand in [x for x in o.split("\n") if x.strip()]:
                        c = rootp / cand
                        if c.is_file():
                            hit = c
                            break
                if hit is None:
                    continue
                try:
                    rel = str(hit.resolve().relative_to(rootp.resolve()))
                except Exception:
                    rel = str(hit)
                key = (rel, ln)
                if key in seen:
                    continue
                seen.add(key)
                out.append((rel, int(ln)))
                if len(out) >= limit:
                    return out
    return out


def parse_symbols(text, limit=4):
    out, seen = [], set()
    for rx in SYMBOL_RES:
        for m in rx.finditer(text):
            s = m.group(1)
            if len(s) < 2 or s in seen:
                continue
            seen.add(s)
            out.append(s)
            if len(out) >= limit:
                return out
    return out


def error_signature(text):
    """The most greppable single line of the error."""
    for line in text.split("\n"):
        s = line.strip()
        if len(s) < 8 or SKIP_FRAME.search(s):
            continue
        if re.search(r"error|fail|exception|panic|assert|expected", s, re.I):
            s = re.sub(r'(?:[A-Za-z]:)?[./\w-]*/[\w./-]+:\d+(:\d+)?', '', s)
            s = re.sub(r'\b0x[0-9a-f]+\b|\b\d{4,}\b', '', s)
            s = re.sub(r'\s+', ' ', s).strip(' -:')
            if len(s) > 12:
                return s[:90]
    return text.strip().split("\n")[0][:90]


# ------------------------------------------------------------------- probe

def read_window(root, rel, line, ctx):
    p = Path(root) / rel if not Path(rel).is_absolute() else Path(rel)
    try:
        lines = p.read_text("utf-8", "replace").split("\n")
    except Exception as e:
        return "-- %s:%d  [unreadable: %s]" % (rel, line, e)
    a = max(0, line - 1 - ctx)
    b = min(len(lines), line + ctx)
    w = ["-- %s:%d  (lines %d-%d)" % (rel, line, a + 1, b)]
    for i in range(a, b):
        mark = ">>" if i == line - 1 else "  "
        w.append("%s%5d| %s" % (mark, i + 1, lines[i][:220]))
    return "\n".join(w)


def grep(root, pattern, literal, cap):
    q = shlex.quote(pattern)
    flag = "-nF" if literal else "-nE"
    in_git = root and Path(root, ".git").exists()
    if in_git:
        cmd = "git grep -I %s %s -- . | head -%d" % (flag, q, cap)
    else:
        cmd = ("grep -rI %s %s . --exclude-dir=node_modules --exclude-dir=.git "
               "--exclude-dir=dist --exclude-dir=build --exclude-dir=venv "
               "--exclude-dir=.venv --exclude-dir=target | head -%d" % (flag, q, cap))
    rc, out = sh(cmd, cwd=root or ".", timeout=60)
    return out.strip()


def cmd_probe(a):
    root = repo_root(a.dir) or os.path.abspath(a.dir)
    slow = stamp_mode(root) == "slow"
    err = ""
    if a.error_file:
        err = Path(a.error_file).read_text("utf-8", "replace")
    if a.error:
        err = (err + "\n" + a.error).strip()
    if not err and not a.cmd:
        print("probe needs --error/--error-file and/or --cmd. See -h.", file=sys.stderr)
        return 2

    j = clamp(a.jobs, min(MAXJ, cpus() * 4))
    jobs = {}

    # 1. repro runs (first one measures duration, then auto flake-check)
    repro = []

    def run_repro(_i):
        t0 = time.time()
        rc, out = sh("set -o pipefail; " + a.cmd, cwd=root, timeout=a.timeout)
        return {"rc": rc, "out": out, "sec": round(time.time() - t0, 1)}

    with cf.ThreadPoolExecutor(max_workers=j) as ex:
        if a.cmd:
            fut_first = ex.submit(run_repro, 0)
        jobs["snapshot"] = ex.submit(
            sh, "bash %s %s" % (shlex.quote(str(SCRIPTS / "snapshot.sh")), shlex.quote(root)),
            None, 120)
        symbols = list(a.symbol or []) + [s for s in parse_symbols(err) if s not in (a.symbol or [])]
        symbols = symbols[:5]
        sig = error_signature(err) if err else ""
        if sig:
            jobs["grep_error"] = ex.submit(grep, root, sig, True, a.max_grep)
        for s in symbols:
            jobs["grep_" + s] = ex.submit(grep, root, s, True, a.max_grep)
        frames = parse_frames(err, root, a.max_frames) if err else []
        for rel, ln in frames:
            jobs["frame_%s_%d" % (rel, ln)] = ex.submit(read_window, root, rel, ln, a.ctx)

        if a.cmd:
            first = fut_first.result()
            repro.append(first)
            extra = 0
            if a.flake_check == "auto":
                extra = 2 if (first["sec"] < 20 and first["rc"] != 0) else 0
            else:
                extra = max(0, clamp(a.flake_check, 1) - 1)
            if extra:
                # serial on purpose: parallel runs in one tree fake flakiness
                repro += [run_repro(i) for i in range(1, extra + 1)]

    # ------------------------------------------------------------ triage
    rcs = [r["rc"] for r in repro]
    sigs = set((r["rc"], error_signature(r["out"])) for r in repro)
    deterministic = (len(sigs) <= 1)
    corpus = err + "\n" + "\n".join(r["out"][-4000:] for r in repro)
    if not deterministic:
        lane, why = "SWARM", "repro is not reproducible: %d distinct outcomes in %d runs (exit codes %s)" % (
            len(sigs), len(repro), rcs)
    elif NULLISH_RE.search(corpus):
        lane, why = "STANDARD", "bad value / resource error: it was created upstream of the crash site"
    elif SWARM_RE.search(corpus):
        lane, why = "SWARM", "text names flakiness, timing, performance or a regression"
    elif COMPILE_RE.search(corpus) and frames:
        lane, why = "FAST", "deterministic compile/name error with a resolved in-repo frame"
    elif COMPILE_RE.search(corpus):
        lane, why = "STANDARD", "compile-class error but no in-repo frame resolved"
    else:
        lane, why = "STANDARD", "reproducible, cause not visible at the error site"

    # ------------------------------------------------------------ output
    o = []
    o.append("S=%s" % SCRIPTS)
    o.append("ROOT=%s" % root)
    # a slow stamp relabels the FAST lane only; the lane decision itself stands
    o.append("LANE: %s  -- %s" % ("SLOW" if slow and lane == "FAST" else lane, why))
    if symbols:
        o.append("SYMBOLS: %s" % ", ".join(symbols))
    if sig:
        o.append("SIGNATURE: %s" % sig)
    o.append("")

    if repro:
        o.append("== REPRO (%d run%s) ==" % (len(repro), "s" if len(repro) > 1 else ""))
        o.append("cmd: %s" % a.cmd)
        o.append("exit codes: %s   seconds: %s" % (rcs, [r["sec"] for r in repro]))
        o.append(tail(repro[0]["out"], a.max_out))
        if not deterministic:
            base_sig = (repro[0]["rc"], error_signature(repro[0]["out"]))
            for r in repro[1:]:
                if (r["rc"], error_signature(r["out"])) != base_sig:
                    o.append("-- differing run (rc=%d) --" % r["rc"])
                    o.append(tail(r["out"], 25))
                    break
        o.append("")

    if frames:
        o.append("== IN-REPO FRAMES (%d, deepest first as printed) ==" % len(frames))
        for rel, ln in frames:
            o.append(jobs["frame_%s_%d" % (rel, ln)].result())
            o.append("")
    elif err:
        o.append("== IN-REPO FRAMES ==")
        o.append("none resolved. Pass --error-file with the full trace, or --symbol <name>.")
        o.append("")

    hits = []
    if sig and jobs.get("grep_error"):
        v = jobs["grep_error"].result()
        if v:
            hits.append(("error text: %s" % sig, v))
    for s in symbols:
        v = jobs["grep_" + s].result()
        if v:
            hits.append(("symbol: %s" % s, v))
    if hits:
        o.append("== GREP ==")
        for title, v in hits:
            o.append("-- %s" % title)
            o.append(head(v, a.max_grep))
        o.append("")

    o.append("== SNAPSHOT ==")
    o.append(head(jobs["snapshot"].result()[1], 45))
    o.append("")

    o.append("== NEXT ==")
    if lane == "FAST":
        o.append("1. Do not draft ROOT CAUSE and do not edit the repo. close prints ROOT CAUSE on the next wake.")
        o.append('2. Do not open a reference file. Do not scan. This message only: write /tmp/exp.json as [{"id":"h1","hypothesis":"<yours>","cmd":"<control command>","env":{},"expect":"treatment_passes","runs":1}] (add "treatment_cmd" or "patch_file" for a one-variable treatment), then run it:')
        o.append("   python3 %s/debug_tool.py experiment --spec /tmp/exp.json -j 8" % SCRIPTS)
        if a.cmd:
            o.append("   Copy this repro quoted. Do not retype it:")
            o.append("   python3 %s/debug_tool.py run -- %s" % (SCRIPTS, shlex.quote(a.cmd)))
        o.append("3. Next wake, one command: python3 %s/debug_tool.py close --experiments <repo>/.debug/experiments.json" % SCRIPTS)
    elif lane == "STANDARD":
        o.append("1. Open references/root-cause-tracing.md only when the crashing line is not where the bad value is created.")
        o.append("2. Write 2 hypotheses, each with a control command and a one-variable treatment. A third only if this experiment is inconclusive.")
        o.append("3. One call proves them all:")
        o.append("   python3 %s/debug_tool.py experiment --template > /tmp/exp.json   # fill it in" % SCRIPTS)
        o.append("   python3 %s/debug_tool.py experiment --spec /tmp/exp.json -j 8" % SCRIPTS)
    else:
        o.append("1. Read references/parallel-playbook.md in the SAME call as the first command below.")
        if slow:
            o.append("2. Measure, do not eyeball. SLOW lane starts at -n 200:")
            o.append("   bash %s/stress.sh -n 200 -- %s" % (SCRIPTS, a.cmd or "<single failing test>"))
        else:
            o.append("2. Measure, do not eyeball. Start at -n 40. Re-run at -n 200 only if the interval is too wide to decide:")
            o.append("   bash %s/stress.sh -n 40 -- %s" % (SCRIPTS, a.cmd or "<single failing test>"))
        o.append("3. Then one experiment call for all hypotheses (see experiment --template).")
    print("\n".join(o))
    return 0


# --------------------------------------------------------------------- run

def cmd_run(a):
    cmds = list(a.cmds)
    if a.file:
        cmds += [l.strip() for l in Path(a.file).read_text().split("\n") if l.strip() and not l.startswith("#")]
    if not cmds:
        print("run needs at least one command. See -h.", file=sys.stderr)
        return 2
    j = clamp(a.jobs, min(MAXJ, len(cmds)))
    root = a.dir

    def one(idx_cmd):
        i, c = idx_cmd
        t0 = time.time()
        rc, out = sh("set -o pipefail; " + c, cwd=root, timeout=a.timeout)
        return {"i": i, "cmd": c, "rc": rc, "sec": round(time.time() - t0, 1), "out": out}

    t_start = time.time()
    res = pmap(one, list(enumerate(cmds)), j)
    wall = time.time() - t_start
    bad = [r for r in res if r["rc"] != 0]
    print("S=%s" % SCRIPTS)
    print("RESULT: %d/%d exited non-zero (%d parallel, %.1fs wall)"
          % (len(bad), len(res), j, wall))
    for r in res:
        print("\n== [%d] rc=%d %.1fs :: %s" % (r["i"], r["rc"], r["sec"], r["cmd"]))
        print(tail(r["out"], a.max_out if r["rc"] != 0 else min(a.max_out, 20)))
    print("\nVERIFIED BY: " + " ; ".join("%s -> rc=%d" % (r["cmd"], r["rc"]) for r in res))
    return 1 if bad else 0


# -------------------------------------------------------------- experiment

TEMPLATE = [
    {
        "id": "h1",
        "hypothesis": "TZ is unset in CI so the date parser falls back to local time",
        "cmd": "npx vitest run src/date.test.ts",
        "env": {"TZ": "UTC"},
        "expect": "treatment_passes",
        "runs": 1
    },
    {
        "id": "h2",
        "hypothesis": "the cache is never invalidated after write",
        "cmd": "npx vitest run src/cache.test.ts",
        "patch_file": "/tmp/h2.diff",
        "expect": "treatment_passes",
        "runs": 1
    },
    {
        "id": "h3",
        "hypothesis": "the failure needs the seed from the full suite",
        "cmd": "npx vitest run src/queue.test.ts",
        "treatment_cmd": "npx vitest run --sequence.shuffle --sequence.seed=1 src/queue.test.ts",
        "expect": "treatment_fails",
        "runs": 5
    }
]


DEFAULT_LINKS = ("node_modules", ".venv", "venv", "vendor/bundle")


def default_links(root):
    """Ignored dependency dirs that exist in root: linked into every worktree."""
    out = []
    for d in DEFAULT_LINKS:
        if os.path.isdir(os.path.join(root, d)):
            rc, _ = sh("git check-ignore -q %s" % shlex.quote(d), cwd=root, timeout=30)
            if rc == 0:
                out.append(d)
    return out


def copy_untracked(root, path):
    """Copy untracked, non-ignored files: HEAD plus the WIP diff misses them."""
    rc, out = sh("git ls-files --others --exclude-standard -z", cwd=root, timeout=120)
    if rc != 0:
        return 0
    n = 0
    for rel in out.split("\0"):
        if not rel:
            continue
        src, dst = os.path.join(root, rel), os.path.join(path, rel)
        if not (os.path.isfile(src) or os.path.islink(src)) or os.path.lexists(dst):
            continue
        os.makedirs(os.path.dirname(dst) or path, exist_ok=True)
        try:
            shutil.copy2(src, dst, follow_symlinks=False)
            n += 1
        except OSError:
            pass
    return n


def make_worktree(root, path, links, wip_patch):
    add = "git worktree add --detach --force %s HEAD" % shlex.quote(path)
    rc, out = sh(add, cwd=root, timeout=300)
    if rc != 0:
        # Under load git now and then cannot read the new worktree's commondir;
        # one retry after a prune turns that into a pass.
        sh("git worktree prune", cwd=root)
        rc, out = sh(add, cwd=root, timeout=300)
    if rc != 0:
        return "worktree add failed: " + tail(out, 5)
    if wip_patch and os.path.getsize(wip_patch) > 0:
        sh("git apply %s" % shlex.quote(wip_patch), cwd=path, timeout=120)
    copy_untracked(root, path)
    for d in links or []:
        src, dst = os.path.join(root, d), os.path.join(path, d)
        if os.path.exists(src) and not os.path.lexists(dst):
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            try:
                os.symlink(src, dst)
            except OSError:
                pass
    return None


def apply_treatment_patch(wt, patch, wip_patch):
    """Apply patch on top of the WIP. If it does not apply there but applies on
    HEAD once the WIP is reversed, the patch already contains the WIP.
    Returns (ok, note)."""
    rc, out = sh("git apply %s" % shlex.quote(patch), cwd=wt, timeout=120)
    if rc == 0:
        return True, ""
    if wip_patch and os.path.getsize(wip_patch) > 0:
        rrc, _ = sh("git apply -R %s" % shlex.quote(wip_patch), cwd=wt, timeout=120)
        if rrc == 0:
            rc2, _ = sh("git apply %s" % shlex.quote(patch), cwd=wt, timeout=120)
            if rc2 == 0:
                return True, "patch already contains the WIP: applied on HEAD"
            sh("git apply %s" % shlex.quote(wip_patch), cwd=wt, timeout=120)
    return False, "patch did not apply: " + tail(out, 4)


def cmd_experiment(a):
    if a.template:
        print(json.dumps(TEMPLATE, indent=2))
        return 0
    root = repo_root(a.dir)
    if not root:
        print("experiment needs a git repository (isolation uses worktrees).", file=sys.stderr)
        return 2
    spec = json.loads(Path(a.spec).read_text()) if a.spec else json.load(sys.stdin)
    if isinstance(spec, dict):
        spec = [spec]
    for i, h in enumerate(spec):
        h.setdefault("id", "h%d" % (i + 1))
        if not h.get("cmd"):
            print("hypothesis %s has no 'cmd'." % h["id"], file=sys.stderr)
            return 2
        if h.get("patch_file"):
            # resolve against the caller's cwd, never the arm's worktree
            pf = os.path.abspath(os.path.expanduser(str(h["patch_file"])))
            if not os.path.isfile(pf):
                print("hypothesis %s: patch_file %s not found (relative paths resolve "
                      "against %s)." % (h["id"], pf, os.getcwd()), file=sys.stderr)
                return 2
            h["patch_file"] = pf
    work =tempfile.mkdtemp(prefix="sdexp.", dir=os.environ.get("TMPDIR", "/tmp"))
    wip = os.path.join(work, "wip.patch")
    with open(wip, "wb") as f:
        subprocess.run("git diff HEAD --binary", shell=True, cwd=root, stdout=f, executable=BASH)

    # Every arm gets its OWN worktree: no state (caches, .pyc, build dirs, DBs) leaks
    # between control and treatment, and both arms run at the same time.
    arms = [(h, side) for h in spec for side in ("control", "treatment")]
    auto_links = default_links(root)
    j = clamp(a.jobs, min(MAXJ, max(2, len(arms))))
    cpu_budget = max(2, cpus())
    if j > cpu_budget * 2:
        print("note: -j %d on %d CPUs; CPU-bound test commands will contend."
              % (j, cpus()), file=sys.stderr)
    print("S=%s\nexperiment: %d hypotheses x 2 arms, %d parallel, work dir %s"
          % (SCRIPTS, len(spec), j, work), file=sys.stderr)

    def run_arm(job):
        h, side = job
        hid = re.sub(r"\W+", "_", str(h["id"]))
        wt = os.path.join(work, "w_%s_%s" % (hid, side))
        r = {"id": h["id"], "side": side, "wt": wt, "fails": None, "out": "", "note": ""}
        links = list(h.get("link") or [])
        links += [d for d in auto_links if d not in links]
        err = make_worktree(root, wt, links, wip)
        if err:
            r["note"] = err
            return r
        if side == "treatment" and h.get("patch_file"):
            ok, note = apply_treatment_patch(wt, h["patch_file"], wip)
            r["note"] = note
            if not ok:
                return r
        if side == "treatment" and h.get("setup"):
            sh(h["setup"], cwd=wt, timeout=h.get("timeout", a.timeout))
        cmd = h.get("treatment_cmd", h["cmd"]) if side == "treatment" else h["cmd"]
        env = dict(h.get("env") or {}) if side == "treatment" else {}
        sub = h.get("cwd", "")
        cwd = os.path.join(wt, sub) if sub else wt
        runs = max(1, int(h.get("runs", 1)))
        fails, last = 0, ""
        for k in range(runs):
            e = dict(env)
            e["SD_EXPERIMENT"] = str(h["id"])
            e["SD_ARM"] = side
            e["SD_RUN"] = str(k)
            e["TMPDIR"] = os.path.join(wt, ".sdtmp%d" % k)
            os.makedirs(e["TMPDIR"], exist_ok=True)
            rc, out = sh(cmd, cwd=cwd, timeout=h.get("timeout", a.timeout), env=e)
            if rc != 0:
                fails += 1
                last = out
            elif not last:
                last = out
        r["fails"], r["runs"], r["out"], r["cmd"] = fails, runs, last, cmd
        return r

    def is_serial(job):
        return int(job[0].get("runs", 1)) > 1

    armres = pmap(run_arm, [job for job in arms if not is_serial(job)], j)
    armres += [run_arm(job) for job in arms if is_serial(job)]
    by = {}
    for r in armres:
        by.setdefault(r["id"], {})[r["side"]] = r

    res = []
    for h in spec:
        c, t = by[h["id"]]["control"], by[h["id"]]["treatment"]
        r = {"id": h["id"], "hypothesis": h.get("hypothesis", ""), "wts": [c["wt"], t["wt"]]}
        if c["fails"] is None or t["fails"] is None:
            r["verdict"] = "INCONCLUSIVE"
            r["note"] = (c["note"] or t["note"] or "arm did not run")
            res.append(r)
            continue
        r["control"] = "%d/%d failed" % (c["fails"], c["runs"])
        r["treatment"] = "%d/%d failed" % (t["fails"], t["runs"])
        arm_note = t.get("note", "")
        expect = h.get("expect", "treatment_passes")
        if expect == "treatment_passes" and c["fails"] == 0:
            r["verdict"], r["note"] = "INCONCLUSIVE", (
                "the control did not reproduce the failure in its worktree; the repro likely "
                "needs a file the worktree lacks - list it under \"link\" or commit it")
        elif c["fails"] == t["fails"]:
            r["verdict"], r["note"] = "REFUTED", "the variable changed nothing"
        elif expect == "treatment_passes" and t["fails"] == 0:
            r["verdict"] = "CONFIRMED"
        elif expect == "treatment_fails" and c["fails"] == 0 and t["fails"] > 0:
            r["verdict"] = "CONFIRMED"
        elif (expect == "treatment_passes" and t["fails"] < c["fails"]) or \
                (expect == "treatment_fails" and t["fails"] > c["fails"]):
            r["verdict"], r["note"] = "INCONCLUSIVE", (
                "the failure rate moved the predicted way but one arm did not pass every run while "
                "the other failed; prove it with stress.sh -b F/N (Fisher p < 0.05)")
        else:
            r["verdict"], r["note"] = "REFUTED", "the outcome moved opposite to the prediction"
        if max(c["runs"], t["runs"]) > 1 and abs(c["fails"] - t["fails"]) < 2:
            r["note"] = (r.get("note", "") + " (difference of 1 run over %d is not significant - "
                         "prove a flaky fix with stress.sh -b F/N, Fisher p < 0.05)" % max(c["runs"], t["runs"])).strip()
        if arm_note:
            r["note"] = (r.get("note", "") + " (" + arm_note + ")").strip()
        log =os.path.join(work, "log.%s.txt" % re.sub(r"\W+", "_", str(h["id"])))
        Path(log).write_text("== control: %s ==\n%s\n\n== treatment: %s ==\n%s\n"
                             % (c.get("cmd", ""), tail(c["out"], 150), t.get("cmd", ""), tail(t["out"], 150)))
        r["log"] = log
        r["evidence"] = tail(t["out"] if t["fails"] else c["out"], 18)
        res.append(r)

    by_h = dict((h["id"], h) for h in spec)
    records = [{"id": r["id"], "verdict": r.get("verdict"),
                "role": (by_h.get(r["id"]) or {}).get("role") or "diagnose"}
               for r in res]
    dest_dir = os.path.join(root, ".debug")
    os.makedirs(dest_dir, exist_ok=True)
    dest = os.path.join(dest_dir, "experiments.json")
    Path(dest).write_text(json.dumps(records))
    print("EXPERIMENTS %s" % dest)

    confirmed = [r for r in res if r["verdict"] == "CONFIRMED"]
    print("\n== EXPERIMENTS ==")
    for r in res:
        print("\n[%s] %s" % (r["verdict"], r["id"]))
        print("  hypothesis: %s" % r["hypothesis"])
        if "control" in r:
            print("  control: %s   treatment: %s" % (r["control"], r["treatment"]))
        if r.get("note"):
            print("  note: %s" % r["note"])
        if r.get("log"):
            print("  log: %s" % r["log"])
        if r.get("evidence"):
            print("  evidence tail:")
            print("\n".join("    " + x for x in r["evidence"].split("\n")[-12:]))
    print("\nSUMMARY: %d CONFIRMED, %d REFUTED, %d INCONCLUSIVE of %d"
          % (len(confirmed), len([r for r in res if r["verdict"] == "REFUTED"]),
             len([r for r in res if r["verdict"] == "INCONCLUSIVE"]), len(res)))
    if len(confirmed) > 1:
        print("More than one CONFIRMED -> one upstream cause or an interaction. Test the combination "
              "or trace upstream before fixing.")
    if not confirmed:
        print("None confirmed -> get new evidence, do not widen the guessing. A candidate FIX that "
              "failed counts toward the 3-fix stop; a diagnostic toggle does not.")
    if not a.keep:
        for r in res:
            for w in r["wts"]:
                sh("git worktree remove --force %s" % shlex.quote(w), cwd=root)
        sh("git worktree prune", cwd=root)
        print("(worktrees removed; logs kept in %s)" % work)
    else:
        print("(worktrees kept in %s)" % work)
    return 0 if confirmed else 1


# -------------------------------------------------------------------- scan

# Effort is the only dial. Deep is Flash at max, not a bigger model.
# light is high: low effort fabricates APIs.
TIERS = {
    "light": ("glm-5.3-flash", "high"),
    "std": ("glm-5.3-flash", "high"),
    "deep": ("glm-5.3-flash", "max"),
}

SYS_PROMPT = (
    "You are a z-debug-worker. Root cause before fix. Evidence means output, traces, "
    "diffs or code you were shown - never a guess. Answer in at most 12 lines, no preamble, "
    "in exactly this shape:\n"
    "VERDICT: CONFIRMED | REFUTED | INCONCLUSIVE\n"
    "EVIDENCE: <file:line or exact output lines>\n"
    "ROOT CAUSE: <lead only; a scan line is not a cause>\n"
    "FIX: <at most 10 lines of diff, or n/a>\n"
    "NEW LEADS: <at most 2, or n/a>\n"
    "A CONFIRMED line is a lead. debug_tool.py close is the only closer."
)

def find_key():
    return zai_client.find_key()


def api_call(key, base, model, effort, system, user, max_tokens, anthropic, client=None):
    if client is None:
        route = "anthropic" if anthropic else "openai"
        client = zai_client.Client(key, base=base, route=route)
    try:
        return client.call(model, effort, system, user, max_tokens)
    except Exception as e:
        return "VERDICT: INCONCLUSIVE\nEVIDENCE: %s" % e


SCAN_STOPWORDS = frozenset(
    "about after also because been before being cause caused causes could does doesn each "
    "error errors every fail failing fails failure from have here into just like made make "
    "makes more most only other over same should some such than that their them then there "
    "they this under used using very were what when where which while will with would wrong "
    "happen happens work works working".split())
SCAN_KEYWORDS = 5
SCAN_WINDOWS = 4
SCAN_WINDOW_CTX = 8
SCAN_CODE_CHARS = 6000


def question_keywords(question, limit=SCAN_KEYWORDS):
    """Content words of the question, stopwords dropped, first-seen order, deduped."""
    out, seen = [], set()
    for w in re.findall(r"[A-Za-z_][\w.]{3,}", question or ""):
        lw = w.lower()
        if lw in SCAN_STOPWORDS or lw in seen:
            continue
        seen.add(lw)
        out.append(w)
        if len(out) >= limit:
            break
    return out


def grep_area(root, area, words, cap):
    """ONE case-insensitive literal grep for all words, scoped to the area."""
    if not words:
        return ""
    pats = " ".join("-e %s" % shlex.quote(w) for w in words)
    if root and Path(root, ".git").exists():
        cmd = "git grep -I -n -i -F %s -- %s | head -%d" % (pats, shlex.quote(area), cap)
    else:
        cmd = ("grep -rIn -H -i -F %s %s --exclude-dir=node_modules --exclude-dir=.git "
               "--exclude-dir=dist --exclude-dir=build --exclude-dir=venv "
               "--exclude-dir=.venv --exclude-dir=target | head -%d"
               % (pats, shlex.quote(area), cap))
    rc, out = sh(cmd, cwd=root or ".", timeout=60)
    return out.strip()


def code_windows(root, hits, limit=SCAN_WINDOWS, ctx=SCAN_WINDOW_CTX, budget=SCAN_CODE_CHARS):
    """Numbered code around the first grep hits; overlapping hits share one window."""
    out, taken, used = [], [], 0
    for line in hits.split("\n"):
        m = re.match(r"([^:]+):(\d+):", line)
        if not m:
            continue
        rel, ln = m.group(1), int(m.group(2))
        if any(r == rel and abs(l - ln) <= ctx for r, l in taken):
            continue
        w = read_window(root, rel, ln, ctx)
        if used + len(w) > budget:
            break
        taken.append((rel, ln))
        out.append(w)
        used += len(w)
        if len(out) >= limit:
            break
    return "\n".join(out)


def build_tasks(a, root):
    if a.tasks:
        t = json.loads(Path(a.tasks).read_text())
        return [{"id": x.get("id", "t%d" % i), "prompt": x["prompt"]} for i, x in enumerate(t)]
    if not a.area:
        return []
    kw = question_keywords(a.question)
    out = []
    for area in a.area:
        rc, files = sh("git ls-files %s 2>/dev/null | head -60" % shlex.quote(area), cwd=root)
        if not files.strip():
            rc, files = sh("find %s -type f | head -60" % shlex.quote(area), cwd=root)
        hits = grep_area(root, area, kw, 30) if kw else ""
        code = code_windows(root, hits) if hits else ""
        out.append({"id": area, "prompt":
                    "AREA: %s\nFILES:\n%s\nMATCHES:\n%s\nCODE:\n%s\nQUESTION: %s\n"
                    "Read only what you were given. Name file:line for anything you claim."
                    % (area, head(files, 60), head(hits, 30), code or "(no match)",
                       a.question or "what here could cause the failure?")})
    return out


def cmd_scan(a):
    root = repo_root(a.dir) or os.path.abspath(a.dir)
    tasks = build_tasks(a, root)
    if not tasks:
        print("scan needs --tasks FILE or one or more --area PATH. See -h.", file=sys.stderr)
        return 2
    shared = ""
    for f in a.context_file or []:
        shared += "\n== %s ==\n%s\n" % (f, head(Path(f).read_text("utf-8", "replace"), 400))
    if a.context:
        shared += "\n== context ==\n" + a.context + "\n"
    shared = shared.strip()

    key, src = find_key()
    model, effort = TIERS[a.tier]
    if a.model:
        model = a.model
    if a.effort:
        effort = a.effort
    model = flash_pin.resolve_http_model(model)

    if not key or a.print_prompts:
        # inside the project: no external_directory prompts for the workers
        d = Path(a.out) if a.out else Path(root) / ".debug" / "scan"
        d.mkdir(parents=True, exist_ok=True)
        # byte-identical prefix across workers; S= fills the agent's <scripts> placeholder
        prefix = SYS_PROMPT + "\n\nS=%s\n\n" % SCRIPTS + shared
        briefs = []
        for t in tasks:
            p = d / ("%s.txt" % re.sub(r"\W+", "_", t["id"]))
            p.write_text(prefix + "\n---\nTASK: " + t["prompt"])
            briefs.append((t["id"], str(p.resolve())))
        print("S=%s" % SCRIPTS)
        print("no API key found -- agent lane." if not key else "prompt files written.")
        print("Dispatch these %d prompts as %s subagents, at most %d per message, in waves "
              "(they are independent):" % (len(briefs), WORKER_AGENT, agent_lanes()))
        for tid, p in briefs:
            print("  %s: %s" % (WORKER_AGENT, p))
        print("Model for each worker: the cheap/fast tier. Each must answer in the VERDICT shape "
              "written at the top of its file.")
        _cap, stall = handoff.lane_policy(handoff.read_mode_stamp())
        print("WATCH: sleep %d && echo LANE-WATCH" % (stall * 60))
        print("NEXT: dispatch the %d %s subagents above in waves of at most %d, plus the WATCH "
              "sleep, then read their VERDICTs." % (len(briefs), WORKER_AGENT, agent_lanes()))
        return 0

    base = zai_client.find_base(a.base or "")
    anthropic = "/anthropic" in base
    j = clamp(a.jobs, min(MAX_API, len(tasks)), MAX_API)
    t0 = time.time()
    print("S=%s\nscan: %d workers, %d parallel, model=%s effort=%s key=%s"
          % (SCRIPTS, len(tasks), j, model, effort, src), file=sys.stderr)

    # one Client shared across the whole pmap -> one AIMD gate actually throttles
    route = "anthropic" if anthropic else "openai"
    client = zai_client.Client(key, base=base, route=route)

    def one(t):
        # byte-identical prefix across workers -> prompt cache hit from request 2
        user = shared + "\n---\nTASK: " + t["prompt"]
        txt = api_call(key, base, model, effort, SYS_PROMPT, user, a.max_tokens, anthropic, client=client)
        return {"id": t["id"], "text": txt.strip()}

    res = pmap(one, tasks, j)
    print("\n== SCAN (%d workers, %.1fs wall) ==" % (len(res), time.time() - t0))
    conf = 0
    for r in res:
        print("\n[%s]" % r["id"])
        print(head(r["text"], 14))
        if r["text"].upper().startswith("VERDICT: CONFIRMED"):
            conf += 1
    print("\nSUMMARY: %d/%d workers said CONFIRMED. That is a lead, not a cause. "
          "debug_tool.py close accepts a ROOT CAUSE only from .debug/experiments.json."
          % (conf, len(res)))
    return 0


# ------------------------------------------------------------ doctor/setup

def classify_cause(records, report):
    """The engine names the cause. A scan sentence and a confident paragraph do not.

    Returns (fail lines, one DECISION line). role=fix is a fix proof, not a cause.
    """
    fails = []
    rows = list(records or [])
    confirmed = [r for r in rows if r.get("verdict") == "CONFIRMED" and r.get("role") != "fix"]
    fixes = [r for r in rows if r.get("verdict") == "CONFIRMED" and r.get("role") == "fix"]
    text = report or ""
    cause_lines = [ln for ln in text.splitlines() if ln.strip().upper().startswith("ROOT CAUSE:")]
    has_cause = bool(cause_lines)
    has_fix = False
    for ln in text.splitlines():
        if not ln.strip().upper().startswith("FIX:"):
            continue
        rest = ln.split(":", 1)[1].strip().lower()
        if rest not in ("", "n/a", "na", "none"):
            has_fix = True
    no_cause = any(ln.strip().upper().startswith("NO CAUSE") for ln in text.splitlines())
    if not rows:
        fails.append("FAIL cause - no experiment record")
        return fails, "DECISION stop"
    if not confirmed:
        if no_cause and not has_cause:
            return fails, "DECISION pick=none"
        fails.append("FAIL cause - no CONFIRMED experiment")
        return fails, "DECISION stop"
    if len(confirmed) > 1:
        ids = ",".join(str(r.get("id")) for r in confirmed)
        fails.append("FAIL cause - %d CONFIRMED (%s); do not pick" % (len(confirmed), ids))
        return fails, "DECISION ask=%s" % confirmed[0].get("id")
    only = str(confirmed[0].get("id"))
    # No report yet: the engine names the only confirmed id. The model does not draft it first.
    if not has_cause and not has_fix:
        return fails, "DECISION pick=%s" % only
    if not has_cause or not re.search(r"\b%s\b" % re.escape(only), text):
        fails.append("FAIL cause - report must name %s" % only)
        return fails, "DECISION stop"
    if has_fix and not fixes:
        fails.append("FAIL fix - no CONFIRMED role=fix experiment")
        return fails, "DECISION stop"
    return fails, "DECISION pick=%s" % only


FALSIFY_TIMEOUT = 600  # close itself re-runs the falsifier, bounded
FALSIFY_ASKS = 2  # a missing or exit-zero falsifier is asked for at most twice


def confirm_falsifier(experiments, records, ident, root):
    """Slow gate: a CONFIRMED diagnose counts only when THIS process re-ran its
    falsify command and saw a non-zero exit. A stored or model-claimed exit
    never passes. The observed exit is written back next to the record as
    falsify_exit; every miss bumps falsify_asks in the same file.

    Returns (passed, observed exit or None, asks after any bump)."""
    rec = next((r for r in records if str(r.get("id")) == ident), None)
    if rec is None:
        return False, None, 1
    rc = None
    cmd = rec.get("falsify")
    if isinstance(cmd, str) and cmd.strip():
        rc, _ = sh(cmd, cwd=root, timeout=FALSIFY_TIMEOUT)
        rec["falsify_exit"] = rc
    try:
        asks = int(rec.get("falsify_asks") or 0)
    except (TypeError, ValueError):
        asks = 0
    ok = rc is not None and rc != 0
    if not ok:
        asks += 1
        rec["falsify_asks"] = asks
    try:
        Path(experiments).write_text(json.dumps(records))
    except OSError:
        pass
    return ok, rc, asks


def cmd_close(a):
    if a.report:
        report = Path(a.report).read_text(encoding="utf-8")
    elif not sys.stdin.isatty():
        report = sys.stdin.read()
    else:
        report = ""
    records = []
    root = None
    slow = False
    if a.experiments and os.path.isfile(a.experiments):
        records = json.loads(Path(a.experiments).read_text(encoding="utf-8"))
        # the stamp lives at the toplevel that owns .debug/, same root `experiment` used
        d = os.path.dirname(os.path.abspath(a.experiments))
        root = repo_root(d) or (os.path.dirname(d) if os.path.basename(d) == ".debug" else d)
        slow = stamp_mode(root) == "slow"
    fails, decision = classify_cause(records, report)
    if slow and decision.startswith("DECISION pick=") and not decision.endswith("pick=none"):
        ident = decision.split("=", 1)[1].strip()
        ok, rc, asks = confirm_falsifier(a.experiments, records, ident, root)
        if not ok:
            why = ("its falsify command re-ran exit %d" % rc
                   if rc is not None else "it has no falsify command to re-run")
            print("FAIL falsify - %s is CONFIRMED but %s" % (ident, why))
            if asks <= FALSIFY_ASKS:
                print("NEXT: nobody is asked. Write ONE falsify command for %s into %s on the "
                      "main thread - a command that exits non-zero when %s is the cause - then "
                      "re-run close (try %d of %d)."
                      % (ident, a.experiments, ident, asks, FALSIFY_ASKS))
            else:
                print("NEXT: falsifier cap reached for %s. Leftover: %s stays unconfirmed "
                      "and close names no cause. Nobody is asked: finish it on the main "
                      "thread - write and run a falsifier for %s yourself, then re-run "
                      "close - and name what is left in the summary."
                      % (ident, ident, ident))
            return 2
    for line in fails:
        print(line)
    if decision.startswith("DECISION pick=") and not decision.endswith("pick=none"):
        ident = decision.split("=", 1)[1].strip()
        named = re.search(r"(?im)^ROOT CAUSE:.*\b%s\b" % re.escape(ident), report or "")
        if not named:
            print("ROOT CAUSE: %s" % ident)
    print(decision)
    if decision.endswith("pick=none"):
        print("NEXT: no experiment is confirmed, so the report says NO CAUSE%s." % (
            "; name what is left in the summary" if slow else ""))
        return 0
    if decision.startswith("DECISION pick="):
        print("NEXT: the cause is the id in that line. Do not name another.")
        return 0
    if slow:
        print("NEXT: do not write a root cause. Nobody is asked: do on the main thread what "
              "the FAIL lines name, then re-run close; name what is left in the summary.")
    else:
        print("NEXT: do not write a root cause. Run the experiment the line names, or ask the user.")
    return 2


def detect_harness():
    if (Path.home() / ".zcode").exists() or os.environ.get("ZCODE"):
        return "zcode"
    return "unknown"


def cmd_doctor(a):
    key, src = find_key()
    root = repo_root(".")
    rows = [
        ("scripts dir", str(SCRIPTS)),
        ("skill dir", str(SKILL)),
        ("python", sys.version.split()[0]),
        ("cpus", str(cpus())),
        ("git repo", root or "NOT IN A GIT REPO (experiment needs one)"),
        ("git", sh("git --version")[1].strip() or "MISSING"),
        ("timeout bin", shutil.which("timeout") or shutil.which("gtimeout") or "missing (-t flags ignored)"),
        ("harness", detect_harness()),
        ("api key", ("%s (...%s)" % (src, key[-4:])) if key else "none -> scan falls back to the agent lane"),
        ("base url", zai_client.find_base(a.base or "")),
        ("tiers", "light=%s/%s  std=%s/%s  deep=%s/%s" % (
            flash_pin.resolve_http_model(TIERS["light"][0]), TIERS["light"][1],
            flash_pin.resolve_http_model(TIERS["std"][0]), TIERS["std"][1],
            flash_pin.resolve_http_model(TIERS["deep"][0]), TIERS["deep"][1])),
    ]
    print("S=%s" % SCRIPTS)
    for k, v in rows:
        print("%-12s %s" % (k + ":", v))
    for s in ("snapshot.sh", "stress.sh", "find-polluter.sh", "_lib.sh"):
        p = SCRIPTS / s
        print("%-12s %s" % (s + ":", "ok" if p.exists() else "MISSING"))
    if root:
        wt = tempfile.mkdtemp(prefix="sdwt.")
        rc, out = sh("git worktree add --detach --force %s HEAD" % shlex.quote(wt + "/w"), cwd=root)
        print("%-12s %s" % ("worktrees:", "ok" if rc == 0 else "FAILED: " + tail(out, 2)))
        sh("git worktree remove --force %s/w" % shlex.quote(wt), cwd=root)
        sh("git worktree prune", cwd=root)
        shutil.rmtree(wt, ignore_errors=True)
    if a.ping:
        if not key:
            print("ping: skipped, no key")
            return 1
        base = zai_client.find_base(a.base or "")
        t0 = time.time()
        txt = api_call(key, base, TIERS["light"][0], "low", "Reply with the single word: ok", "ping", 32,
                       "/anthropic" in base)
        print("ping: %.1fs -> %s" % (time.time() - t0, txt.strip()[:80]))
    return 0


SETUP = {
    "zcode": """# ZCode
# Settings -> Model Settings -> Z.ai account or API key; thinking effort is per-model in the UI.
# Skill:  ~/.zcode/skills/z-systematic-debugging/SKILL.md
Run `sh install-zcode.sh` from the z-skills checkout instead of copying the file raw: it installs this skill to ~/.zcode/skills/ and copies agents/z-debug-worker.md verbatim into ~/.zcode/agents/ (no model id: it follows the session model; `thoughtLevel: max`).
# export ZAI_API_KEY=<GLM Coding Plan key>   # so debug_tool.py scan can fan out by itself
# export DEEPSEEK_API_KEY=<your DeepSeek key>   # instead, for a deepseek pin in ~/.zcode/z-flash
# Foreground subagents run truly in parallel here: the agent lane of `scan` is fine on ZCode.""",
}


def cmd_setup(a):
    print(SETUP[a.harness])
    return 0


# -------------------------------------------------------------------- main

def main(argv=None):
    p = argparse.ArgumentParser(prog="debug_tool.py", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = p.add_subparsers(dest="cmd")

    q = sp.add_parser("probe", help="whole evidence phase in ONE call")
    q.add_argument("--error", help="error/stack text")
    q.add_argument("--error-file", help="file containing the error/stack text")
    q.add_argument("--cmd", help="minimal repro command (run filtered, with timeout)")
    q.add_argument("--symbol", action="append", help="extra symbol to grep and trace; repeatable")
    q.add_argument("--flake-check", default="auto", help="auto (default) or N repro runs")
    q.add_argument("--ctx", type=int, default=30, help="lines around each frame (default 30)")
    q.add_argument("--max-frames", type=int, default=6)
    q.add_argument("--max-grep", type=int, default=12)
    q.add_argument("--max-out", type=int, default=60, help="lines of repro output kept")
    q.add_argument("--timeout", type=int, default=600)
    q.add_argument("-j", "--jobs", default=0)
    q.add_argument("--dir", default=".")
    q.set_defaults(fn=cmd_probe)

    q = sp.add_parser("run", help="N shell commands in parallel, one call")
    q.add_argument("cmds", nargs="*")
    q.add_argument("--file", help="file with one command per line")
    q.add_argument("-j", "--jobs", default=0)
    q.add_argument("--timeout", type=int, default=1800)
    q.add_argument("--max-out", type=int, default=60)
    q.add_argument("--dir", default=".")
    q.set_defaults(fn=cmd_run)

    q = sp.add_parser("experiment", help="control-vs-treatment hypotheses in isolated worktrees")
    q.add_argument("--spec", help="JSON file (default: stdin)")
    q.add_argument("--template", action="store_true", help="print a fill-in spec and exit")
    q.add_argument("-j", "--jobs", default=0)
    q.add_argument("--timeout", type=int, default=900)
    q.add_argument("--keep", action="store_true")
    q.add_argument("--dir", default=".")
    q.set_defaults(fn=cmd_experiment)

    q = sp.add_parser("scan", help="judgment workers fanned out to the model API")
    q.add_argument("--tasks", help="JSON [{id,prompt}]")
    q.add_argument("--area", action="append", help="path to investigate; repeatable")
    q.add_argument("--question", help="the question each worker answers")
    q.add_argument("--context-file", action="append", help="shared context, byte-identical across workers")
    q.add_argument("--context", help="shared context string")
    q.add_argument("--tier", choices=list(TIERS), default="std")
    q.add_argument("--model")
    q.add_argument("--effort", choices=["low", "high", "max"])
    q.add_argument("--base", help="API base url")
    q.add_argument("--max-tokens", type=int, default=1200)
    q.add_argument("--print-prompts", action="store_true", help="write prompts for the agent lane instead")
    q.add_argument("--out", help="dir for prompt files")
    q.add_argument("-j", "--jobs", default=0)
    q.add_argument("--dir", default=".")
    q.set_defaults(fn=cmd_scan)

    q = sp.add_parser("close", help="accept a root cause only from experiment records")
    q.add_argument("--report", help="report file (default: stdin)")
    q.add_argument("--experiments", help="experiments.json written by experiment")
    q.set_defaults(fn=cmd_close)

    q = sp.add_parser("doctor", help="environment check")
    q.add_argument("--ping", action="store_true")
    q.add_argument("--base")
    q.set_defaults(fn=cmd_doctor)

    q = sp.add_parser("setup", help="print harness config")
    q.add_argument("--harness", choices=list(SETUP), required=True)
    q.set_defaults(fn=cmd_setup)

    a = p.parse_args(argv)
    if not getattr(a, "fn", None):
        p.print_help()
        return 2
    return a.fn(a)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BrokenPipeError:
        try:
            sys.stdout.close()
        except Exception:
            pass
        os._exit(0)
    except KeyboardInterrupt:
        sys.exit(130)
