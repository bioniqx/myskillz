#!/usr/bin/env python3
"""plan_tool.py v9 GLM - deterministic engine + in-process 8-way fan-out.
Stdlib only, Python 3.8+. Tuned on GLM-5.3-Flash; runs on every declared session model and harness.

  brief     [SPEC] [--thorough]        repo+spec+patterns in ONE call (replaces Phase 0)
  build     PLAN --spec S [opts]       validate -> fan out writers -> lint+repair -> review -> assemble
  contracts PLAN [--spec S]            validate only; agent lane: write briefs + print DISPATCH
  wait      PLAN [--review]            agent lane: block until every task file lints OK
  review    PLAN [--all]               agent lane: pick risky tasks, write reviewer briefs
  assemble  PLAN [--clean]             full check + render canonical plan
  check     PLAN [--spec S]            inline path (N <= 1 task, or PACE short / fast): check + render
  lint-task PLAN TASKFILE [--mark ok|rev]
  hook-lint                            PostToolUse hook -> additionalContext
  doctor                               lane / key / model / connectivity report
  setup     [--apply]                  install the ZCode subagents (dry-run by default)
Common: --allow WORD exempts a placeholder/portability hit. Exit 0 = OK, 1 = errors.
A slow mode stamp (<repo>/.claude/dev-team/mode, first field 'slow') refuses the
check inline path, makes build repairs default to 3, always runs the wide-contract
split, and makes a task body that quotes an atom with no assertion-shaped token an ERR.
"""
import argparse, ast, json, os, re, shlex, shutil, subprocess, sys, tempfile, textwrap, threading, time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import flash_pin  # vendored by _shared/sync.sh
import zai_client  # vendored by _shared/sync.sh
import decide
import handoff
SKILL_DIR = os.path.dirname(HERE)
TOOL = os.path.abspath(__file__)
MAX_WORKERS = 8           # provider limit: concurrent model calls (threads, writers, reviewers)
DEFAULT_AGENT_CAP = handoff.FAST_AGENT_CAP  # subagent fallback; the api lane stays at MAX_WORKERS
WRITER_GROUP_MAX = 4      # tasks per writer group (fits the 24-step agent budget)
DEFAULT_LANE_WIDTH = handoff.FAST_AGENT_CAP  # agent-lane rows per message; ceiling is SLOW_AGENT_CAP

# ---- GLM routing -------------------------------------------------------
# tier -> (api model id, reasoning effort, agent-lane model id; real ids only, no alias jargon)
GLM = {
    "light": ("glm-5.3-flash", "high", "glm-5.3-flash"),
    "std":   ("glm-5.3-flash", "high", "glm-5.3-flash"),
    "deep":  ("glm-5.3-flash", "max",  "glm-5.3-flash"),
}
DEEP_WORDS = ("auth", "password", "token", "secret", "migration", "concurrent",
              "thread", "lock", "race", "payment", "billing")
_IGNORE_HEAD = ("non-goal", "out of scope", "background", "revision history",
                "references", "glossary", "table of contents")
ASSERT_RE = re.compile(r"\b(assert|assertEqual|assertTrue|assertFalse|pytest\.raises)\b|expect\(")
TIER_RANK = {"light": 0, "std": 1, "deep": 2}
DEFAULT_BASE = "https://api.z.ai/api/coding/paas/v4"
KEY_ENV = ("PLAN_API_KEY", "ZAI_API_KEY", "Z_AI_API_KEY", "GLM_API_KEY", "ZHIPUAI_API_KEY",
           "ANTHROPIC_AUTH_TOKEN")

ID_RE = r"T\d{2,3}"
CONTRACT_HEAD = re.compile(r"^####\s+(%s)\s*[:·—-]\s*(.+?)\s*$" % ID_RE)
FIELD = re.compile(r"^-\s+(Depends|Parallel|Files|Produces|Consumes|Read|Spec|Tier):\s*(.*)$")
TASK_HEAD = re.compile(r"^###\s+(%s)\s*:\s*(.+?)\s*$" % ID_RE)
TICK = re.compile(r"`([^`\n]+)`")
BARE_FILENAMES = {"Makefile", "makefile", "GNUmakefile", "Dockerfile", "Containerfile", "Gemfile",
                  "Rakefile", "Procfile", "Justfile", "justfile", "Vagrantfile", "Brewfile",
                  "Pipfile", "Jenkinsfile", "Caddyfile", "LICENSE", "README", "CHANGELOG"}
TASKS_MARK = "<!-- TASKS -->"
WAVES_OPEN, WAVES_CLOSE = "<!-- WAVES -->", "<!-- /WAVES -->"

PLACEHOLDERS_CS = [r"\bTBD\b", r"\bTODO\b", r"\bFIXME\b", r"\bXXX\b"]
PLACEHOLDERS = [r"implement(ed)? later",
    r"fill in (the )?details", r"add appropriate (error handling|validation)",
    r"handle (the )?edge cases", r"similar to (task\s*|T)\d+", r"same as (task\s*|T)\d+",
    r"write tests for the above", r"\.\.\.\s*(rest|remaining) of", r"your code here"]
PORTABILITY = [r"\bsub-?skills?\b", r"\bsubagents?\b", r"\bslash commands?\b",
    r"\b(Task|Agent|Edit|Write|Read|Bash) tool\b", r"\bClaude\b", r"\bAnthropic\b",
    r"\bOpenCode\b", r"\bZCode\b", r"\bGLM\b", r"\bCopilot\b", r"\bCursor (IDE|editor|agent)\b",
    r"\binvoke (the |a )?skill\b"]
PH_RE = [re.compile(p) for p in PLACEHOLDERS_CS] + [re.compile(p, re.I) for p in PLACEHOLDERS]
PO_RE = [re.compile(p, re.I) for p in PORTABILITY]
INLINE_CODE_RE = re.compile(r"`[^`\n]+`")
URL_RE = re.compile(r"https?://\S+")

PROTOCOL = """## Execution Protocol (for any AI agent or human engineer)

1. A task may start only when every task in its **Depends** and **Runs after**
   lists is complete. Single worker: run tasks in ID order.
2. Parallel workers: follow **Execution Waves**. Tasks in the same wave touch
   disjoint files and MAY run concurrently (marked `[P]`). Never run two tasks
   that modify the same file at once.
3. Within a task, execute steps top to bottom and mark each checkbox `- [x]`
   when done. To resume, continue from the first unchecked step.
4. Run every command exactly as written and compare with **Expected**. On
   mismatch, stop and fix before continuing.
5. Code blocks are the implementation - copy them verbatim. Signatures under
   **Interfaces** are contracts with other tasks: never rename, reorder
   parameters, or change types.
6. Commit exactly where the plan says, with the given message, staging only the
   listed paths. Never batch commits across tasks.
7. **Global Constraints** apply to every task.
8. If anything is ambiguous, missing, or contradicts the codebase, STOP and ask
   the requester. Do not invent behavior.
"""
NOTE = """> **Execution note:** This plan is self-contained and tool-agnostic. Any AI
> agent or human engineer can execute it with only a shell, a code editor, and
> git. Follow the Execution Protocol below."""


# ------------------------------------------------------------------ utils
def num(tid):
    return int(tid[1:])


def norm_path(p):
    p = re.sub(r":\d+(-\d+)?$", "", p.strip())
    while p.startswith("./"):
        p = p[2:]
    return p


def load(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def save(path, text):
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp-")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def touch(path):
    with open(path, "w") as f:
        f.write(str(time.time()))


def repo_root(start):
    d = os.path.abspath(start if os.path.isdir(start) else os.path.dirname(os.path.abspath(start)))
    while True:
        if os.path.exists(os.path.join(d, ".git")):
            return d
        nd = os.path.dirname(d)
        if nd == d:
            return os.getcwd()
        d = nd


def qtool():
    return "python3 " + shlex.quote(TOOL)


def default_work(plan):
    p = os.path.abspath(plan)
    return os.path.join(os.path.dirname(p), ".work", os.path.splitext(os.path.basename(p))[0])


def load_work(plan):
    w = default_work(plan)
    try:
        return w, json.loads(load(os.path.join(w, "work.json")))
    except (OSError, ValueError):
        return w, {}


def report(errs, warns, ok_msg, extra=None):
    for w in warns:
        print("WARN " + w)
    for e in errs:
        print("ERR  " + e)
    if errs:
        print("FAIL: %d error(s)" % len(errs))
        return 1
    if ok_msg:
        print(ok_msg)
    for line in extra or []:
        print(line)
    return 0


def sh(cmd, cwd=None, timeout=8):
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
        return p.stdout if p.returncode == 0 else ""
    except Exception:
        return ""


# ------------------------------------------------------------------ harness + credentials
def detect_harness():
    """('zcode'|'unknown', evidence)."""
    for k in os.environ:
        if k.startswith("ZCODE") or k.startswith("Z_CODE"):
            return "zcode", k
    path = os.path.join(os.path.expanduser("~"), ".zcode")
    if os.path.isdir(path):
        return "zcode", path
    return "unknown", "-"



def find_credentials():
    """-> (key, base_url, protocol, source) ; key may be None. Never reads ANTHROPIC_BASE_URL."""
    base = zai_client.find_base(os.environ.get("PLAN_BASE_URL", ""))
    key, source = zai_client.find_key(extra_env=("PLAN_API_KEY",))
    return key, base, protocol_for(base), source or "-"


def protocol_for(base):
    """openai (default coding endpoint) unless base contains '/anthropic'."""
    b = (base or "").lower()
    if os.environ.get("PLAN_PROTOCOL"):
        return os.environ["PLAN_PROTOCOL"]
    if "/anthropic" in b:
        return "anthropic"
    return "openai"


def model_for(tier, api=True):
    m, effort, alias = GLM.get(tier, GLM["std"])
    m = os.environ.get("PLAN_MODEL_DEEP" if tier == "deep" else "PLAN_MODEL_STD", m)
    m = flash_pin.resolve_http_model(m)
    alias = flash_pin.resolve_http_model(alias)
    return (m, effort) if api else (alias, effort)


def workers_cap(requested=None):
    v = os.environ.get("PLAN_MAX_WORKERS", "").strip()
    cap = int(v) if v.isdigit() and int(v) > 0 else MAX_WORKERS
    return max(1, min(MAX_WORKERS, requested or cap))


def run_recon(steps) -> dict:
    """Run read-only recon steps concurrently; return name -> result in input order."""
    if not steps:
        return {}
    done = pmap(lambda pair: (pair[0], pair[1][1]()), list(enumerate(steps)), workers_cap())
    return {steps[i][0]: value for i, value in sorted(done)}


def agent_cap():
    v = os.environ.get("ZCODE_MAX_CONCURRENT_SUBAGENTS", "").strip()
    ceiling = handoff.SLOW_AGENT_CAP
    default, _stall = handoff.lane_policy(handoff.read_mode_stamp())
    if v.isdigit() and int(v) > 0:
        return min(ceiling, int(v)), "ZCODE_MAX_CONCURRENT_SUBAGENTS"
    return default, ""


def lane_width():
    """Agent-lane rows one message may start. PLAN_LANE_WIDTH overrides; ceiling is the SLOW cap.
    0 gives 1. Empty or non-numeric follows the mode (3 FAST, 4 SLOW). The api lane stays at 8."""
    v = os.environ.get("PLAN_LANE_WIDTH", "").strip()
    ceiling = handoff.SLOW_AGENT_CAP
    default, _stall = handoff.lane_policy(handoff.read_mode_stamp())
    if v.isdigit():
        return max(1, min(ceiling, int(v)))
    return default


def writer_group_count(n_tasks, cap):
    """Writer groups for n_tasks; every group holds at most WRITER_GROUP_MAX tasks.
    One task per writer up to cap, never more than 4 per writer."""
    if n_tasks <= 0:
        return 0
    need = -(-n_tasks // WRITER_GROUP_MAX)
    return max(need, min(cap, n_tasks))


# ------------------------------------------------------------------ http fan-out
class Budget:
    """Shared failure budget so a dead endpoint aborts fast instead of every worker retrying."""
    def __init__(self, limit=8):
        self.lock = threading.Lock()
        self.left = limit
        self.reason = ""

    def blown(self):
        with self.lock:
            return self.left <= 0

    def hit(self, why):
        with self.lock:
            self.left -= 1
            if not self.reason:
                self.reason = why


_CLIENT_LOCK = threading.Lock()


def _client_for(cfg):
    """One zai_client.Client (and its AIMD gate) shared by every call_model() call for this cfg."""
    with _CLIENT_LOCK:
        c = cfg.get("_client")
        if c is None:
            c = zai_client.Client(cfg["key"], base=cfg["base"], route=cfg["protocol"])
            cfg["_client"] = c
        return c


def call_model(cfg, system_blocks, user_text, tier, budget, max_tokens=16000, timeout=900):
    """One completion via the shared zai_client.Client (AIMD gate + retries live there).
    Returns (text, error)."""
    model, effort = model_for(tier)
    if budget.blown():
        return "", "aborted: %s" % budget.reason
    client = _client_for(cfg)
    client.timeout = timeout
    try:
        text = client.call(model, effort, system_blocks[0], user_text, max_tokens, retries=3)
        return (text, "") if text else ("", "empty response")
    except zai_client.ApiError as e:
        budget.hit(str(e))
        return "", str(e)


def pmap(fn, items, workers):
    if not items:
        return []
    with ThreadPoolExecutor(max_workers=max(1, min(workers, MAX_WORKERS, len(items)))) as ex:
        return list(ex.map(fn, items))
# ------------------------------------------------------------------ parsing
def section(text, title):
    """Body of '## <title>' up to the next level-2 heading or marker."""
    out, on = [], False
    for l in text.splitlines():
        if re.match(r"^##\s+%s\b" % re.escape(title), l):
            on = True
            continue
        if on and (re.match(r"^##\s", l) or l.strip() in (TASKS_MARK, WAVES_OPEN)):
            break
        if on:
            out.append(l)
    return "\n".join(out).strip() if on else None


def parse_contracts(text):
    lines = text.splitlines()
    start = next((i for i, l in enumerate(lines) if re.match(r"^##\s+Contracts\b", l)), None)
    if start is None:
        return None, ["no '## Contracts' section"]
    cs, errs, cur, field = [], [], None, None
    for i in range(start + 1, len(lines)):
        l = lines[i]
        if re.match(r"^##\s", l) or l.strip() in (TASKS_MARK, WAVES_OPEN) or TASK_HEAD.match(l):
            break
        m = CONTRACT_HEAD.match(l)
        if m:
            cur = {"id": m.group(1), "name": m.group(2), "line": i + 1, "raw": {}, "text": [l]}
            cs.append(cur)
            field = None
            continue
        if cur is None:
            continue
        if l.strip():
            cur["text"].append(l)
        f = FIELD.match(l)
        if f:
            field = f.group(1)
            if field in cur["raw"]:
                errs.append("%s: duplicate field %s" % (cur["id"], field))
            cur["raw"][field] = f.group(2)
            continue
        if field and l.strip():
            cur["raw"][field] += "\n" + l
    for c in cs:
        r = c["raw"]
        c["text"] = "\n".join(c["text"])
        c["deps"] = re.findall(ID_RE, r.get("Depends", ""))
        c["files"] = [norm_path(x) for x in TICK.findall(r.get("Files", ""))]
        c["produces"] = TICK.findall(r.get("Produces", ""))
        c["reads"] = [norm_path(x) for x in TICK.findall(r.get("Read", ""))]
        cons, ext = [], []
        s = r.get("Consumes", "")
        for m in TICK.finditer(s):
            tail = s[m.end():m.end() + 40].lower()
            (ext if "existing" in tail.split("`")[0] else cons).append(m.group(1))
        c["consumes"], c["external"], c["consumes_explicit"] = cons, ext, "Consumes" in r
        c["spec"] = [(int(a), int(b or a)) for a, b in re.findall(r"L(\d+)(?:\s*-\s*L?(\d+))?", r.get("Spec", ""))]
        t = r.get("Tier", "").strip().lower()
        c["tier"] = t if t in TIER_RANK else "std"
        if t and t not in TIER_RANK:
            errs.append("%s: Tier must be light|deep (got %r)" % (c["id"], t))
        if not c["files"]:
            errs.append("%s: '- Files:' needs at least one `backticked` path" % c["id"])
    return cs, errs


def scan(text, allow, label, skip_contracts=False, fenced_placeholders=False):
    errs, inside = [], False
    lines = text.splitlines()
    fmask = fence_mask(lines)
    for n, l in enumerate(lines, 1):
        if skip_contracts:
            if re.match(r"^##\s+Contracts\b", l):
                inside = True
            elif re.match(r"^##\s", l) or l.strip() in (TASKS_MARK, WAVES_OPEN):
                inside = False
        if inside:
            continue
        if fmask[n - 1]:
            # fenced code: placeholders still count (opt-in), portability never does
            if not fenced_placeholders:
                continue
            checks, clean = (("placeholder", PH_RE),), l
        else:
            checks, clean = (("placeholder", PH_RE), ("portability", PO_RE)), URL_RE.sub(" ", INLINE_CODE_RE.sub(" ", l))
        for kind, pats in checks:
            for p in pats:
                for m in p.finditer(clean):
                    if not allow_hit(m.group(0), allow):
                        errs.append("%s:%d %s %r: %s" % (label, n, kind, m.group(0), l.strip()[:100]))
    return errs


def code_blocks(text):
    """[(info, body, start_line)] ; None if a fence is unbalanced."""
    blocks, open_n, info, buf, start = [], 0, "", [], 0
    for n, l in enumerate(text.splitlines(), 1):
        m = re.match(r"^\s*(`{3,}|~{3,})(.*)$", l)
        if m and open_n == 0:
            open_n, info, buf, start = len(m.group(1)), m.group(2).strip(), [], n
            continue
        if m and len(m.group(1)) >= open_n and not m.group(2).strip():
            blocks.append((info, "\n".join(buf), start))
            open_n = 0
            continue
        if open_n:
            buf.append(l)
    return None if open_n else blocks


# ------------------------------------------------------------------ analysis
def analyze(cs, spec_path=None, repo=None):
    errs, warns = [], []
    if not cs:
        return ["Contracts section has no '#### TNN: Name' entries"], warns
    width = 3 if len(cs) > 99 else 2
    for i, c in enumerate(cs, 1):
        want = "T%0*d" % (width, i)
        if c["id"] != want:
            errs.append("%s: expected id %s (sequential, zero-padded, no gaps)" % (c["id"], want))
    cmap = {c["id"]: c for c in cs}
    if len(cmap) != len(cs):
        errs.append("duplicate task ids")
    producers = {}
    for c in cs:
        for s in c["produces"]:
            if s in producers:
                warns.append("%s and %s both produce `%s`" % (producers[s], c["id"], s))
            producers.setdefault(s, c["id"])
    for c in cs:
        deps = set()
        for d in c["deps"]:
            if d not in cmap:
                errs.append("%s: depends on unknown %s" % (c["id"], d))
            elif num(d) >= num(c["id"]):
                errs.append("%s: depends on later/self task %s (deps must have lower ids)" % (c["id"], d))
            else:
                deps.add(d)
        if not c["consumes_explicit"]:
            c["consumes"] = [s for d in sorted(deps, key=num) for s in cmap[d]["produces"]]
        for s in c["consumes"]:
            src = producers.get(s)
            if src is None:
                errs.append("%s: consumes `%s` which no task produces verbatim (fix signature or mark '(existing)')" % (c["id"], s))
            elif src == c["id"]:
                continue
            elif num(src) > num(c["id"]):
                errs.append("%s: consumes `%s` from later task %s - renumber so producers come first" % (c["id"], s, src))
            else:
                deps.add(src)
        c["deps_all"] = sorted(deps, key=num)
        c["consumers"] = []
    for c in cs:
        for s in c["consumes"]:
            src = producers.get(s)
            if src and src != c["id"] and src in cmap:
                cmap[src]["consumers"].append((c["id"], s))
    # ancestors over declared + derived deps
    anc = {}
    for c in cs:
        a = set()
        for d in c["deps_all"]:
            a.add(d)
            a |= anc.get(d, set())
        anc[c["id"]] = a
    # same-file ordering: each file forms an ID-ordered chain
    owners = {}
    for c in cs:
        c["after"] = []
        for f in dict.fromkeys(c["files"]):
            owners.setdefault(f, []).append(c["id"])
    for f, ts in owners.items():
        for prev, cur in zip(ts, ts[1:]):
            if prev not in anc[cur] and prev not in cmap[cur]["after"]:
                cmap[cur]["after"].append(prev)
        if len(ts) >= 4:
            warns.append("hot file `%s` is touched by %d tasks (%s) - it serializes them; split it or wire it in one final task" % (f, len(ts), ", ".join(ts)))
    wave = {}
    for c in cs:
        preds = c["deps_all"] + c["after"]
        wave[c["id"]] = 1 + max([wave[p] for p in preds if p in wave] or [0])
    by = {}
    for c in cs:
        c["wave"] = wave[c["id"]]
        by.setdefault(c["wave"], []).append(c["id"])
    for c in cs:
        c["p"] = len(by[c["wave"]]) > 1
    if repo:
        for c in cs:
            for r in c["reads"]:
                if not os.path.isfile(os.path.join(repo, r)):
                    warns.append("%s: Read path `%s` not found" % (c["id"], r))
    if spec_path:
        for item in spec_coverage(cs, spec_path):
            if item.startswith("spec uncovered") and any(tok in item.lower() for tok in _IGNORE_HEAD):
                continue
            errs.append(item)
    errs += external_symbol_errs(cs, repo)
    return errs, warns


def external_symbol_errs(cs, repo):
    errs = []
    ident = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
    for c in cs:
        for sig in c.get("external") or []:
            m = ident.search(sig)
            if not m:
                continue
            name = m.group(0)
            reads = c.get("reads") or []
            if not reads:
                errs.append("%s: existing symbol %s is not in a Read file" % (c["id"], name))
                continue
            found = False
            for rel in reads:
                if not repo:
                    break
                p = os.path.join(repo, rel)
                if not os.path.isfile(p) or os.path.getsize(p) > 1_000_000:
                    continue
                try:
                    blob = open(p, encoding="utf-8", errors="replace").read()
                except OSError:
                    continue
                if name in blob:
                    found = True
                    break
            if not found:
                errs.append("%s: existing symbol %s is not in a Read file" % (c["id"], name))
    return errs


def raise_tiers(cs, spec_path):
    notes = []
    if not spec_path or not os.path.isfile(spec_path):
        return notes
    lines = load(spec_path).splitlines()
    word = re.compile(r"\b(" + "|".join(DEEP_WORDS) + r")\b", re.I)
    for c in cs:
        if c.get("tier") == "deep":
            continue
        blob = []
        for a, b in c.get("spec") or []:
            blob.extend(lines[max(0, a - 1):b])
        m = word.search("\n".join(blob))
        if m:
            old = c.get("tier") or "std"
            c["tier"] = "deep"
            notes.append("TIER %s %s -> deep (%s)" % (c["id"], old, m.group(1).lower()))
    return notes


def atom_errs(cs, spec_path, plan):
    if not spec_path or not os.path.isfile(spec_path):
        return []
    atoms = decide.extract_atoms(load(spec_path))
    if not atoms:
        return []
    lines = load(spec_path).splitlines()
    homes = {"out-of-scope": ""}
    m = re.search(r"(?im)^\*\*Out of scope:\*\*\s*(.+)$", plan or "")
    if m:
        homes["out-of-scope"] = m.group(1)
    for c in cs:
        blob = []
        for a, b in c.get("spec") or []:
            blob.extend(lines[max(0, a - 1):b])
        homes[c["id"]] = "\n".join(blob)
    return decide.coverage(atoms, homes)


def slow_mode(root):
    """True when the first field of <root>/.claude/dev-team/mode is 'slow'."""
    try:
        with open(os.path.join(root, ".claude", "dev-team", "mode"), encoding="utf-8") as fh:
            fields = fh.readline().split()
    except OSError:
        return False
    return bool(fields) and fields[0] == "slow"


def spec_atoms(spec, root):
    """Frozen spec atoms for the SLOW task lint; None unless the stamp is slow."""
    if not spec or not os.path.isfile(spec) or not slow_mode(root):
        return None
    return decide.extract_atoms(load(spec)) or None


def assert_count(body):
    return len(ASSERT_RE.findall(body or ""))


def rewrite_ok(body, new):
    """A reviewer rewrite is kept only when it keeps every assertion and every atom the body had."""
    if assert_count(new) < assert_count(body):
        return False
    for atom in decide.extract_atoms(body):
        if atom in body and atom not in new:
            return False
    return True


def _strip_fences(text):
    return "\n".join(l for l in text.splitlines() if not re.match(r"^\s*(`{3,}|~{3,})", l))


def _remap_depends(text, mapping):
    def sub(m):
        ids = TICK.findall(m.group(0))
        return "- Depends: " + ", ".join("`%s`" % mapping.get(x, x) for x in ids)
    return re.sub(r"(?m)^- Depends:.*$", sub, text)


def renumber_contracts(lst, extra_map=None):
    """Rebuild sequential ids over lst in order, rewriting each header and Depends line.
    extra_map covers ids that left the list (a dep on a split contract maps to its last part)."""
    width = 3 if len(lst) > 99 else 2
    new_ids = ["T%0*d" % (width, j) for j in range(1, len(lst) + 1)]
    mapping = {c["id"]: nid for c, nid in zip(lst, new_ids)}
    mapping.update(extra_map or {})
    for c, nid in zip(lst, new_ids):
        first, _, rest = c["text"].partition("\n")
        m = CONTRACT_HEAD.match(first)
        c["text"] = _remap_depends("#### %s: %s\n%s" % (nid, m.group(2) if m else c["id"], rest), mapping)
        c["id"] = nid
        c["deps"] = [mapping.get(d, d) for d in c.get("deps") or []]
    return lst


def rewrite_contracts_section(plan, lst):
    """Rebuild the plan's '## Contracts' section from the contract texts, in order."""
    lines = plan.splitlines()
    start = next((i for i, l in enumerate(lines) if re.match(r"^##\s+Contracts\b", l)), None)
    if start is None:
        return plan
    end = start + 1
    while end < len(lines) and not (re.match(r"^##\s", lines[end])
                                    or lines[end].strip() in (TASKS_MARK, WAVES_OPEN)
                                    or TASK_HEAD.match(lines[end])):
        end += 1
    section = lines[start] + "\n\n" + "\n\n".join(c["text"] for c in lst) + "\n"
    rest = lines[end:]
    return "\n".join([section] + rest) if rest else section


def split_enabled(no_split, slow):
    """Under SLOW the wide-contract split always runs: --no-split is a FAST-only escape."""
    return slow or not no_split


def split_wide(cfg, plan, cs, spec, repo, budget=None):
    """One Flash split proposal per over-wide contract, inside `build` (at most three extra
    calls, never a fourth orchestrator turn). A split replaces the contract only when the
    linter, atom coverage and the file partition all still hold; otherwise the original stays."""
    notes = []
    if not spec or not os.path.isfile(spec):
        return cs, plan, notes
    spec_lines = load(spec).splitlines()
    budget = budget or Budget()
    wide_ids = [c["id"] for c in cs
                if sum(max(0, b - a + 1) for a, b in c.get("spec") or []) > 80
                or len(c.get("files") or []) > 4][:3]
    for oid in wide_ids:
        c = next((x for x in cs if x["id"] == oid), None)
        if c is None:
            continue
        i = cs.index(c)
        blob = "\n".join("\n".join(spec_lines[max(0, a - 1):b]) for a, b in c.get("spec") or [])
        user = (c["text"] + "\n\nSpec lines it names:\n\n" + blob + "\n\n"
                "Split this contract. Reply with ONLY two or three `#### Tnn: Name` contract blocks that "
                "partition the Files list (every file exactly once, no overlap) and cover the same Spec "
                "line ranges. Copy the Produces/Consumes/Read/Tier fields; order the blocks so the "
                "first can be built first.")
        new = []
        text, err = call_model(cfg, ["You split implementation-plan contracts. Reply with the requested "
                                     "blocks only."], user, "std", budget)
        if not err:
            parsed, perrs = parse_contracts("## Contracts\n" + _strip_fences(text))
            if not perrs and parsed and 2 <= len(parsed) <= 3:
                new = parsed
                for x in new:
                    x["text"] = _strip_fences(x["text"]).strip("\n")
        sets = [set(x.get("files") or []) for x in new]
        old_files = set(c.get("files") or [])
        partitioned = (bool(new) and bool(old_files)
                       and not any(a & b for j, b in enumerate(sets) for a in sets[:j])
                       and set().union(*sets) == old_files)
        if not partitioned:
            notes.append("SPLIT %s rejected" % oid)
            continue
        k = len(new)
        trial = cs[:i] + new + cs[i + 1:]
        renumber_contracts(trial, {oid: trial_ids_for(len(trial))[i + k - 1]})
        errs, _ = analyze(trial, spec, repo)
        errs += atom_errs(trial, spec, plan)
        if errs:
            notes.append("SPLIT %s rejected" % oid)
            continue
        notes.append("SPLIT %s -> %s" % (oid, " ".join(x["id"] for x in trial[i:i + k])))
        cs, plan = trial, rewrite_contracts_section(plan, trial)
    return cs, plan, notes


def trial_ids_for(n):
    width = 3 if n > 99 else 2
    return ["T%0*d" % (width, j) for j in range(1, n + 1)]


def spec_coverage(cs, spec_path):
    try:
        lines = load(spec_path).splitlines()
    except OSError as e:
        return ["spec unreadable: %s" % e]
    out = ["%s: no 'Spec: L<a>-<b>' pointer" % c["id"] for c in cs if not c["spec"]]
    ranges = [r for c in cs for r in c["spec"]]
    for c in cs:
        for a, b in c["spec"]:
            if a < 1 or b > len(lines) or a > b:
                out.append("%s: Spec range L%d-%d outside spec (1-%d)" % (c["id"], a, b, len(lines)))
    heads = [(i + 1, l.strip()) for i, l in enumerate(lines) if re.match(r"^#{1,6}\s", l)]
    for k, (ln, h) in enumerate(heads):
        end = (heads[k + 1][0] - 1) if k + 1 < len(heads) else len(lines)
        body = [x for x in range(ln + 1, end + 1) if lines[x - 1].strip()]
        if body and not any(a <= x <= b for x in body for a, b in ranges):
            out.append("spec uncovered L%d-%d %s" % (ln, end, h[:70]))
    return out


def waves_block(cs):
    by = {}
    for c in cs:
        by.setdefault(c["wave"], []).append(c)
    rows = ["## Execution Waves", "",
            "Every task in a wave has all its Depends/Runs-after tasks in earlier waves. Tasks in the",
            "same wave touch disjoint files, so a wave's `[P]` tasks may all run at once.", ""]
    for k in sorted(by):
        rows.append("- **Wave %d:** %s" % (k, ", ".join(c["id"] + (" [P]" if c["p"] else "") for c in by[k])))
    width = max(len(v) for v in by.values())
    return "\n".join(rows), len(by), width


# ------------------------------------------------------------------ task bodies
GEN_LINE = re.compile(r"^\*\*(Depends|Runs after):\*\*")


def strip_generated(section_text):
    """Remove heading / Depends / Runs after / Interfaces that precede **Files:** (script regenerates them)."""
    lines = section_text.strip("\n").splitlines()
    fi = next((i for i, l in enumerate(lines) if l.strip().startswith("**Files:**")), None)
    head, rest = (lines[:fi], lines[fi:]) if fi is not None else ([], lines)
    out, i = [], 0
    while i < len(head):
        l = head[i]
        if TASK_HEAD.match(l) or GEN_LINE.match(l):
            i += 1
            continue
        if l.strip() == "**Interfaces:**":
            i += 1
            while i < len(head) and (not head[i].strip() or head[i].lstrip().startswith("- ") or head[i].startswith("  ")):
                i += 1
            continue
        out.append(l)
        i += 1
    body = "\n".join(out + rest).strip()
    body = re.sub(r"\n-{3,}\s*$", "", body).strip()
    return body + "\n"


def render_task(c, body):
    rows = ["### %s: %s%s" % (c["id"], c["name"], " [P]" if c["p"] else ""), "",
            "**Depends:** %s" % (", ".join(c["deps_all"]) or "—")]
    if c["after"]:
        rows += ["", "**Runs after:** %s (same files)" % ", ".join(c["after"])]
    iface = []
    if c["consumes"]:
        iface.append("- Consumes: " + "; ".join("`%s`" % s for s in c["consumes"]))
    if c["external"]:
        iface.append("- Uses existing: " + "; ".join("`%s`" % s for s in c["external"]))
    if c["produces"]:
        iface.append("- Produces: " + "; ".join("`%s`" % s for s in c["produces"]))
    if iface:
        rows += ["", "**Interfaces:**"] + iface
    return "\n".join(rows) + "\n\n" + body.strip() + "\n"


def files_block(body):
    lines = body.splitlines()
    fi = next((i for i, l in enumerate(lines) if l.strip().startswith("**Files:**")), None)
    if fi is None:
        return None
    paths = []
    for l in lines[fi + 1:]:
        if not l.strip():
            if paths:
                break
            continue
        if not l.lstrip().startswith("- ") or l.lstrip().startswith("- ["):
            break
        toks = TICK.findall(l)
        if toks:
            first = toks[0]  # the path; a later `span` on the same line is just an annotation
            if "/" in first or "." in first or norm_path(first) in BARE_FILENAMES:
                paths.append(norm_path(first))
    return paths


def syntax_errors(blocks, label):
    errs = []
    for info, src, line in blocks:
        words = info.lower().replace("{", " ").replace("}", " ").split()
        if not words or "fragment" in words or not src.strip():
            continue
        lang = words[0]
        where = "%s: code block at body L%d (%s)" % (label, line, lang)
        hint = " - fix it, or open the fence as ```%s fragment if intentionally partial" % lang
        try:
            if lang in ("python", "py", "python3"):
                flags = getattr(ast, "PyCF_ALLOW_TOP_LEVEL_AWAIT", 0)
                compile(textwrap.dedent(src), "<block>", "exec", flags=flags, dont_inherit=True)
            elif lang == "json":
                json.loads(src)
            elif lang == "toml":
                try:
                    import tomllib
                except ImportError:
                    continue
                tomllib.loads(src)
            elif lang in ("bash", "sh") and shutil.which("bash"):
                p = subprocess.run(["bash", "-n"], input=src, capture_output=True, text=True, timeout=10)
                if p.returncode:
                    errs.append("%s: %s%s" % (where, p.stderr.strip().splitlines()[-1][:160], hint))
            elif lang in ("js", "javascript", "mjs", "cjs") and shutil.which("node"):
                ext = ".mjs" if re.search(r"^\s*(import|export)\s", src, re.M) else ".cjs"
                with tempfile.NamedTemporaryFile("w", suffix=ext, delete=False) as tf:
                    tf.write(src)
                try:
                    p = subprocess.run(["node", "--check", tf.name], capture_output=True, text=True, timeout=15)
                finally:
                    os.unlink(tf.name)
                if p.returncode:
                    msg = [x for x in p.stderr.splitlines() if "Error" in x] or p.stderr.splitlines() or ["syntax error"]
                    errs.append("%s: %s%s" % (where, msg[0][:160], hint))
        except SyntaxError as e:
            errs.append("%s: python syntax line %s: %s%s" % (where, e.lineno, e.msg, hint))
        except ValueError as e:
            errs.append("%s: %s%s" % (where, str(e)[:160], hint))
        except Exception as e:  # tomllib.TOMLDecodeError, timeouts
            errs.append("%s: %s%s" % (where, str(e)[:160], hint))
    return errs


SHELL_LANGS = ("", "bash", "sh", "shell", "zsh", "console")
COMMIT_ALL = re.compile(r"^-[^-mFCcS]*a")
GIT_ADD = re.compile(r"^\s*git add\s+(.+)$")


def git_add_args(src):
    """Argument strings of every `git add` command in a shell block, split on &&, || and ;."""
    out = []
    for line in src.splitlines():
        for seg in re.split(r"&&|\|\||;", line):
            m = GIT_ADD.match(seg)
            if m and m.group(1).strip():
                out.append(m.group(1).strip())
    return out


def heading_outside_fences(body):
    """True when a '#', '##' or '###' heading sits outside every code fence."""
    fence = 0
    for l in body.splitlines():
        m = re.match(r"^\s*(`{3,}|~{3,})(.*)$", l)
        if m:
            if not fence:
                fence = len(m.group(1))
                continue
            if len(m.group(1)) >= fence and not m.group(2).strip():
                fence = 0
                continue
        if not fence and re.match(r"^#{1,3}\s", l):
            return True
    return False


SLOW_ASSERT_RE = re.compile(r"\b(?:assert|assertEqual|assertTrue|assertFalse|pytest\.raises)\b"
                            r"|(?i:\bexpect\b)|\bCHECK\b")


def run_expected_spans(body):
    """Fenced code blocks that sit between a `Run:` line and its `Expected:` line."""
    spans, in_run, buf, open_n = [], False, [], 0
    for l in body.splitlines():
        m = re.match(r"^\s*(`{3,}|~{3,})(.*)$", l)
        if open_n:
            if m and len(m.group(1)) >= open_n and not m.group(2).strip():
                if in_run:
                    spans.append("\n".join(buf))
                open_n = 0
            else:
                buf.append(l)
            continue
        if m:
            open_n, buf = len(m.group(1)), []
            continue
        if re.match(r"^\s*(\*\*)?Expected:", l):
            in_run = False
        elif re.match(r"^\s*(\*\*)?Run:", l):
            in_run = True
    return spans


def atom_token_errs(body, atoms, label):
    """SLOW lint: an atom a task quotes needs an assertion-shaped token - assert,
    expect or CHECK anywhere in the body, or that atom inside a Run/Expected fence."""
    if not atoms or SLOW_ASSERT_RE.search(body):
        return []
    quoted = []
    for atom in atoms:
        if atom.isdigit():
            if atom in decide.INTEGER.findall(body):
                quoted.append(atom)
        elif any(atom in m.group(1) for rx in (TICK, decide.QUOTED, decide.SINGLE)
                 for m in rx.finditer(body)):
            quoted.append(atom)
    fenced = run_expected_spans(body)
    return ["%s: atom %r is quoted with no assertion-shaped token "
            "(assert, expect, CHECK, or a Run/Expected fence)" % (label, a[:70])
            for a in quoted if not any(a in s for s in fenced)]


def lint_body(c, body, allow, label, repo=None, earlier_files=(), prev_asserts=None, slow_atoms=None):
    """prev_asserts: the count stored in <task>.md.asserts; a lower new count is an ERR.
    slow_atoms: frozen spec atoms; when set (SLOW stamp), a quoted atom with no
    assertion-shaped token is an ERR."""
    errs, warns = [], []
    if heading_outside_fences(body):
        errs.append("%s: '#', '##' or '###' heading inside a task body breaks plan structure (use '####' or bold)" % label)
    paths = files_block(body)
    if paths is None:
        errs.append("%s: body must start with a '**Files:**' list" % label)
        paths = []
    contract = set(c["files"])
    for p in paths:
        if p not in contract:
            errs.append("%s: Files lists `%s` which is not in the contract Files (breaks parallel safety)" % (label, p))
    for f in c["files"]:
        if f not in paths:
            errs.append("%s: contract file `%s` missing from the **Files:** list" % (label, f))
    if repo:
        for l in body.splitlines():
            m = re.match(r"^\s*-\s+(Create|Modify)\s*:\s*`([^`]+)`", l)
            if not m:
                continue
            p = norm_path(m.group(2))
            exists = os.path.exists(os.path.join(repo, p))
            if m.group(1) == "Create" and exists:
                warns.append("%s: Create `%s` already exists - should it be Modify?" % (label, p))
            if m.group(1) == "Modify" and not exists and p not in earlier_files:
                warns.append("%s: Modify `%s` does not exist and no earlier task creates it" % (label, p))
    for s in c["produces"]:
        if s not in body:
            errs.append("%s: produced signature not written verbatim in the body: `%s`" % (label, s))
    steps = [int(x) for x in re.findall(r"^- \[[ x]\] \*\*Step (\d+)", body, re.M)]
    if not steps:
        errs.append("%s: no '- [ ] **Step N: ...**' checkboxes" % label)
    elif steps != list(range(1, len(steps) + 1)):
        errs.append("%s: steps must be numbered 1..%d in order (got %s)" % (label, len(steps), steps))
    blocks = code_blocks(body)
    if blocks is None:
        errs.append("%s: unbalanced code fence" % label)
        blocks = []
    elif not blocks:
        errs.append("%s: no code block" % label)
    if "git commit" not in body:
        errs.append("%s: no commit step" % label)
    lines = body.splitlines()
    in_fence = False
    for i, l in enumerate(lines):
        if re.match(r"^\s*(`{3,}|~{3,})", l):
            in_fence = not in_fence
        if in_fence or not re.match(r"^\s*(\*\*)?Run:", l):
            continue
        ok = False
        for m in lines[i + 1:]:
            if re.match(r"^\s*(\*\*)?Expected:", m):
                ok = True
                break
            if re.match(r"^\s*(\*\*)?Run:", m) or re.match(r"^- \[[ x]\] \*\*Step", m):
                break
        if not ok and not re.search(r"Expected:", l):
            errs.append("%s: 'Run:' at body L%d has no 'Expected:' before the next Run/Step" % (label, i + 1))
    if prev_asserts is not None and assert_count(body) < prev_asserts:
        errs.append("%s: assertion count dropped from %d" % (label, prev_asserts))
    for info, src, line in blocks:
        for args in git_add_args(src):
            try:
                toks = [t for t in shlex.split(args) if not t.startswith("-")]
            except ValueError:
                toks = args.split()
            bad = [t for t in toks if t in (".", "*", ":/") or "*" in t]
            if bad or re.search(r"(^|\s)(-A|--all|-u)\b", args):
                errs.append("%s: `git add %s` - stage explicit paths from Files only" % (label, args))
                continue
            for t in toks:
                t = norm_path(t)
                if t in contract:
                    continue
                if any(f.startswith(t.rstrip("/") + "/") for f in contract):
                    warns.append("%s: `git add %s` stages a directory - prefer explicit file paths" % (label, t))
                else:
                    errs.append("%s: `git add` path `%s` is not in the contract Files" % (label, t))
    errs += commit_errors(blocks, label)
    errs += syntax_errors(blocks, label)
    errs += scan(body, allow, label, fenced_placeholders=True)
    errs += atom_token_errs(body, slow_atoms, label)
    return errs, warns




# ------------------------------------------------------------------ briefs
def numbered(path, a, b, width=5):
    try:
        lines = load(path).splitlines()
    except (OSError, UnicodeDecodeError):
        return None
    a, b = max(1, a), min(len(lines), b)
    return "\n".join("%*d| %s" % (width, i, lines[i - 1]) for i in range(a, b + 1))


def merge_ranges(rs):
    out = []
    for a, b in sorted(rs):
        if out and a <= out[-1][1] + 1:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def inline_files(paths, repo, budget_lines=1500, per_file=400):
    inl, refs, used = [], [], 0
    for p in dict.fromkeys(paths):
        full = os.path.join(repo, p)
        if not os.path.isfile(full):
            continue
        try:
            if os.path.getsize(full) > 250000:
                refs.append("%s (large)" % p)
                continue
            text = load(full)
        except (OSError, UnicodeDecodeError):
            continue
        n = len(text.splitlines())
        if n <= per_file and used + n <= budget_lines:
            used += n
            inl.append("#### `%s` (%d lines)\n\n````text\n%s\n````" % (p, n, numbered(full, 1, n)))
        else:
            refs.append("%s (%d lines)" % (p, n))
    return inl, refs


def partition(cs, k):
    if len(cs) <= k:
        return [[c] for c in cs]
    w = [2.0 + sum(b - a + 1 for a, b in c["spec"]) / 30.0 + 0.5 * len(c["files"]) + 0.5 * len(c["produces"]) for c in cs]

    def groups(limit):
        out, cur, acc = [], [], 0.0
        for c, x in zip(cs, w):
            if cur and acc + x > limit:
                out.append(cur)
                cur, acc = [], 0.0
            cur.append(c)
            acc += x
        return out + ([cur] if cur else [])

    lo, hi = max(w), sum(w)
    for _ in range(50):
        mid = (lo + hi) / 2
        if len(groups(mid)) <= k:
            hi = mid
        else:
            lo = mid
    out = groups(hi)
    weight = {id(c): x for c, x in zip(cs, w)}
    while len(out) < k:  # use every free slot: split the heaviest multi-task group
        cand = [g for g in out if len(g) > 1]
        if not cand:
            break
        g = max(cand, key=lambda g: sum(weight[id(c)] for c in g))
        i = out.index(g)
        half, acc, total = 1, 0.0, sum(weight[id(c)] for c in g)
        for j, c in enumerate(g[:-1], 1):
            acc += weight[id(c)]
            if acc >= total / 2:
                half = j
                break
        out[i:i + 1] = [g[:half], g[half:]]
    return out


def cap_groups(parts, size=WRITER_GROUP_MAX):
    """Split any group longer than `size` into consecutive chunks of at most `size`."""
    out = []
    for g in parts:
        out += [g[i:i + size] for i in range(0, len(g), size)]
    return out


def plan_header(plan):
    lines = plan.splitlines()
    first = next((i for i, l in enumerate(lines) if re.match(r"^##\s", l)), len(lines))
    return "\n".join(l for l in lines[:first] if not l.startswith(">")).strip()


def ref_path(*parts):
    return os.path.join(SKILL_DIR, *parts)


def body_rules():
    try:
        return load(ref_path("references", "body-rules.md")).strip()
    except OSError:
        return "Write the task body: **Files:** list, then numbered `- [ ] **Step N:**` TDD steps with real code, every Run: followed by Expected:, final git commit staging only the contract files."


def shared_prefix(plan, repo):
    """Byte-identical for every writer of one plan -> the cacheable prompt prefix."""
    parts = ["# Task-body writing rules (binding)", "", body_rules(),
             "", "# Plan header", "", plan_header(plan)]
    for title in ("Global Constraints", "References", "File Structure"):
        s = section(plan, title)
        if s:
            parts += ["", "# " + title, "", s]
    ref = section(plan, "References")
    if ref:
        inl, _ = inline_files([norm_path(x) for x in TICK.findall(ref)], repo, budget_lines=900)
        if inl:
            parts += ["", "# Shared reference files (with line numbers)", ""] + inl
    return "\n".join(parts).strip() + "\n"


def task_block(c, spec_path, repo, with_files=True):
    """Per-task part of a brief: contract, wiring, spec excerpt, inlined files."""
    blk = ["# Contract %s (locked - do not change signatures or file list)" % c["id"], "", c["text"], "",
           "- Resolved Depends: %s" % (", ".join(c["deps_all"]) or "none")]
    if c["after"]:
        blk.append("- Runs after (same files): %s - write steps that stay valid after their edits" % ", ".join(c["after"]))
    for s in c["consumes"]:
        blk.append("- Consumes `%s` - call it exactly like this" % s)
    for t, s in c["consumers"]:
        blk.append("- %s will call your `%s` - make it complete and exact" % (t, s))
    parts = ["\n".join(blk)]
    if spec_path and c["spec"]:
        ex = [numbered(spec_path, a, b) or "" for a, b in merge_ranges(c["spec"])]
        parts.append("# Spec excerpt for %s\n\n````text\n%s\n````" % (c["id"], "\n  ...\n".join(ex)))
    if with_files:
        inl, refs = inline_files(list(c["files"]) + list(c["reads"]), repo, budget_lines=1200)
        if inl:
            parts.append("# Existing files for %s (line numbers are real - use them for Modify ranges)\n\n%s"
                         % (c["id"], "\n\n".join(inl)))
        if refs:
            parts.append("# Not inlined (too large) - assume nothing about their contents\n\n"
                         + "\n".join("- `%s`" % r for r in refs))
    return "\n\n".join(parts)


API_WRITER_TAIL = """# Your output

Write the body of task {ID} now.

1. Output the body and nothing else: no greeting, no explanation, no summary, no
   fenced wrapper around the whole answer.
2. Start with the line `**Files:**`. End with the final commit step.
3. Between these exact markers:

<<<BODY {ID}>>>
...body...
<<<END {ID}>>>
"""

API_REPAIR = """The body you wrote for {ID} failed the deterministic linter.

{ERRORS}

Rewrite the COMPLETE corrected body of {ID}. Same markers, same rules. Change
only what the errors require; keep everything that was already correct.

<<<BODY {ID}>>>
...body...
<<<END {ID}>>>
"""

API_REVIEW_TAIL = """# Your job

Below is the current body of {ID}. The deterministic linter already enforces
structure, placeholders, portability, file ownership, signatures, Run/Expected,
git-add scope and code-block syntax. Judge only what a script cannot see:

1. Spec alignment - a requirement in the excerpt is missing or contradicted.
2. Correctness - the test would not fail first or pass after; wrong command or
   expected output; code that cannot run (bad import, wrong API, missing fixture).
3. Buildability - an engineer following the steps literally gets stuck or builds
   the wrong thing.
4. Contract use - a consumed signature is called differently from its contract.

Ignore wording and style. If nothing would break implementation, reply with the
single line `APPROVED` and nothing else. Otherwise output the complete corrected
body between the markers (contract signatures and the Files list unchanged).

# Current body of {ID}

{BODY}

<<<BODY {ID}>>>
...corrected body...
<<<END {ID}>>>
"""


FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")


def extract_body(text, tid):
    """Pull the task body out of a model reply: markers first, then tolerant fallbacks."""
    m = re.search(r"<<<BODY\s+%s>>>\s*\n(.*?)\n?<<<END\s+%s>>>" % (tid, tid), text, re.S)
    body = (m.group(1) if m else text).strip()
    lines = body.splitlines()
    while lines and not lines[0].strip():
        lines.pop(0)
    # a whole-answer wrapper fence: first line opens it, last non-empty line closes it
    if lines and FENCE_RE.match(lines[0]):
        j = len(lines) - 1
        while j > 0 and not lines[j].strip():
            j -= 1
        if j > 0 and FENCE_RE.match(lines[j]):
            lines = lines[1:j]
    body = "\n".join(lines)
    i = body.find("**Files:**")
    if i > 0:
        body = body[i:]
    return body.strip() + "\n"


def writer_brief(plan_path, plan, cs_group, cmap, work, spec_path, repo, allow):
    """Agent-lane brief file: invariant prefix first (cache), then the assignment."""
    ids = [c["id"] for c in cs_group]
    outs = {c["id"]: os.path.join(work, "tasks", c["id"] + ".md") for c in cs_group}
    lint = "; ".join("%s lint-task %s %s" % (qtool(), shlex.quote(plan_path), shlex.quote(outs[t])) for t in ids)
    try:
        tmpl = load(ref_path("z-task-writer-prompt.md"))
    except OSError:
        tmpl = "# Writer brief: {TASKS}\n\nWrite each OUT file, then run LINT.\n\nOUT:\n{OUT}\n\nLINT: `{LINT}`\n"
    head = tmpl.replace("{TASKS}", ", ".join(ids)).replace("{LINT}", lint) \
               .replace("{OUT}", "\n".join("- %s -> `%s`" % (t, outs[t]) for t in ids))
    parts = [shared_prefix(plan, repo), head] + [task_block(c, spec_path, repo) for c in cs_group]
    return "\n\n".join(parts) + "\n"


def reviewer_brief(plan_path, plan, cs_group, work, spec_path, repo):
    try:
        tmpl = load(ref_path("z-plan-reviewer-prompt.md"))
    except OSError:
        tmpl = "# Reviewer brief: {TASKS}\n\nFiles:\n{FILES}\n\nLINT: `{LINT}`\n"
    files = [os.path.join(work, "tasks", c["id"] + ".md") for c in cs_group]
    lint = "; ".join("%s lint-task %s %s --mark rev" % (qtool(), shlex.quote(plan_path), shlex.quote(f)) for f in files)
    parts = [tmpl.replace("{TASKS}", ", ".join(c["id"] for c in cs_group)).replace("{LINT}", lint)
             .replace("{FILES}", "\n".join("- `%s`" % f for f in files))]
    gc = section(plan, "Global Constraints")
    if gc:
        parts.append("# Global Constraints\n\n" + gc)
    parts += [task_block(c, spec_path, repo, with_files=False) for c in cs_group]
    return "\n\n".join(parts) + "\n"


def group_tier(g):
    return max((c["tier"] for c in g), key=lambda t: TIER_RANK[t])


def row_model(g, kind):
    """Model id for one dispatch row; the tuned agents pin the same model in frontmatter."""
    return model_for("deep" if kind == "review" else group_tier(g), api=False)[0]


def row_agent(g, installed):
    """Agent one writer row dispatches: the tuned writer, the tuned deep writer for
    deep-tier groups, `general-purpose` when the tuned agents are not installed."""
    if not installed:
        return "general-purpose"
    return "z-plan-task-writer-deep" if group_tier(g) == "deep" else "z-plan-task-writer"


def group_span(g):
    return g[0]["id"] if len(g) == 1 else "%s-%s" % (g[0]["id"], g[-1]["id"])


def dispatch_lines(groups, work, kind, installed=True):
    rows = []
    sub = "review-briefs" if kind == "review" else "briefs"
    for gid, g in groups:
        model = row_model(g, kind)
        if kind == "write":
            rows.append("%-4s %-25s %-13s %-9s %s" % (gid, row_agent(g, installed), model,
                                                      group_span(g), os.path.join(work, sub, gid + ".md")))
        else:
            rows.append("%-4s %-7s %-9s %s" % (gid, model, group_span(g),
                                               os.path.join(work, sub, gid + ".md")))
    return rows


def agent_installed(name="z-plan-task-writer"):
    base = os.path.join(os.path.expanduser("~"), ".zcode", "agents")
    return base if os.path.isfile(os.path.join(base, name + ".md")) else None


# ------------------------------------------------------------------ shared prep
def prepare(plan_path, spec, allow):
    plan = load(plan_path)
    cs, errs = parse_contracts(plan)
    if cs is None:
        return plan, None, None, errs, []
    repo = repo_root(plan_path)
    e2, warns = analyze(cs, spec, repo)
    errs += e2 + atom_errs(cs, spec, plan)
    errs += scan(plan.split(TASKS_MARK, 1)[0], allow, os.path.basename(plan_path), skip_contracts=True)
    warns += raise_tiers(cs, spec)
    return plan, cs, repo, errs, warns


def task_path(work, tid):
    return os.path.join(work, "tasks", tid + ".md")


def lint_one(cs, c, body, allow, repo, slow_atoms=None):
    earlier = {f for x in cs if num(x["id"]) < num(c["id"]) for f in x["files"]}
    return lint_body(c, strip_generated(body), allow, c["id"], repo, earlier, slow_atoms=slow_atoms)


def resume_todo(cs, work, resume):
    """Tasks the build still has to write. With resume, a task is skipped only when its
    .ok mark is at least as new as its body (done_state), so an edited body is re-linted."""
    if not resume:
        return list(cs)
    return [c for c in cs if done_state(task_path(work, c["id"]), "ok") != "done"]


def leftover_review_items(cs, work, review_results, picked):
    """Review work the in-wave submissions did not cover: tasks that already
    passed in an earlier run (--resume) and so never went through write_one."""
    out = []
    for c in cs:
        tid = c["id"]
        if tid in review_results:
            continue
        p = task_path(work, tid)
        if not os.path.exists(p + ".ok"):
            continue
        why = picked(c, load(p), os.path.exists(p + ".warn"))
        if why:
            out.append((c, why))
    return out


# ------------------------------------------------------------------ build (API lane)
def cmd_build(a):
    t0 = time.time()
    plan_path = os.path.abspath(a.plan)
    spec = os.path.abspath(a.spec) if a.spec else None
    plan, cs, repo, errs, warns = prepare(plan_path, spec, a.allow)
    if errs:
        return report(errs, warns, "")
    slow = slow_mode(repo)
    slow_atoms = spec_atoms(spec, repo)
    if a.repairs is None:
        a.repairs = 3 if slow else 2
    work = default_work(plan_path)
    os.makedirs(os.path.join(work, "tasks"), exist_ok=True)
    save(os.path.join(work, "work.json"), json.dumps({
        "plan": plan_path, "spec": spec, "repo": repo, "allow": a.allow,
        "tasks": [c["id"] for c in cs], "review": []}, indent=1))
    if slow:
        print("SLOW | repairs %d | split always (mode stamp)" % a.repairs)

    key, base, proto, src = find_credentials()
    if a.lane == "agent" or (a.lane == "auto" and not key):
        return build_agent_lane(a, plan_path, plan, cs, repo, work, spec, warns, key, src)
    if not key:
        return report(["no API key found (checked %s and harness config files); "
                       "run `%s doctor`, or use --lane agent" % (", ".join(KEY_ENV), qtool())], warns, "")

    cfg = {"key": key, "base": base, "protocol": proto}
    workers = workers_cap(a.workers)
    budget = Budget(limit=max(4, workers // 4))
    if split_enabled(a.no_split, slow):
        override = os.environ.get("PLAN_MODEL_DEEP", "")
        if override and override != GLM["deep"][0]:
            print("OUT OF BAR PLAN_MODEL_DEEP=%s (the bar is %s at max); the split pass is skipped"
                  % (override, GLM["deep"][0]))
        else:
            cs, plan, split_notes = split_wide(cfg, plan, cs, spec, repo, budget)
            for line in split_notes:
                print(line)
            if any(" -> " in n for n in split_notes):
                save(plan_path, plan)
                info = json.loads(load(os.path.join(work, "work.json")))
                info["tasks"] = [c["id"] for c in cs]
                save(os.path.join(work, "work.json"), json.dumps(info, indent=1))
    prefix = shared_prefix(plan, repo)
    allow = list(a.allow)
    todo = resume_todo(cs, work, a.resume)
    for line in warns:  # TIER notes and other informational warnings reach this lane too
        print(line)
    print("LANE api | %s | %s | key %s | %d writers | %d/%d tasks"
          % (proto, base, src, min(workers, len(todo) or 1), len(todo), len(cs)))
    sys.stdout.flush()

    results = {}
    review_results = {}

    def _picked(c, body, warned):
        """Pick reasons for ONE task, verbatim from the removed post-wave review pick."""
        why = []
        if a.thorough:
            why.append("all")
        if c["tier"] == "deep":
            why.append("deep")
        if len(body.splitlines()) > 250:
            why.append("long")
        if len(c["consumes"]) >= 3:
            why.append("consumes%d" % len(c["consumes"]))
        if c["consumers"]:
            why.append("producer")
        if warned:
            why.append("warn")
        return why

    def write_one(c):
        tid = c["id"]
        user = task_block(c, spec, repo) + "\n\n" + API_WRITER_TAIL.replace("{ID}", tid)
        text, err = call_model(cfg, [prefix], user, c["tier"], budget, max_tokens=a.max_tokens)
        if err:
            return (tid, "FAIL", err, 0)
        body = extract_body(text, tid)
        rounds = 0
        while True:
            e, w = lint_one(cs, c, body, allow, repo, slow_atoms)
            if not e or rounds >= a.repairs or budget.blown():
                break
            rounds += 1
            fix = API_REPAIR.replace("{ID}", tid).replace("{ERRORS}", "\n".join("- " + x for x in e[:20]))
            text2, err2 = call_model(cfg, [prefix], user + "\n\n---\n\n" + body + "\n\n---\n\n" + fix,
                                     c["tier"], budget, max_tokens=a.max_tokens)
            if err2:
                break
            body = extract_body(text2, tid)
        save(task_path(work, tid), body)
        if not e:
            touch(task_path(work, tid) + ".ok")
            save(task_path(work, tid) + ".asserts", str(assert_count(body)))
            if w:
                save(task_path(work, tid) + ".warn", "\n".join(w))
            why = _picked(c, body, bool(w))
            if not a.no_review and not budget.blown() and why:
                review_results[tid] = review_one((c, why))
        return (tid, "OK" if not e else "LINT", "; ".join(e[:2]), rounds)

    def review_one(item):
        c, _ = item
        tid = c["id"]
        p = task_path(work, tid)
        body = load(p)
        user = (task_block(c, spec, repo, with_files=False) + "\n\n"
                + API_REVIEW_TAIL.replace("{ID}", tid).replace("{BODY}", body))
        text, err = call_model(cfg, [prefix], user, "deep", budget, max_tokens=a.max_tokens)
        if err or text.strip().upper().startswith("APPROVED"):
            return 0
        new = extract_body(text, tid)
        if len(new.strip()) < 80:
            return 0
        if not rewrite_ok(body, new):
            return 0
        e_new, _ = lint_one(cs, c, new, allow, repo, slow_atoms)
        e_old, _ = lint_one(cs, c, body, allow, repo, slow_atoms)
        if len(e_new) <= len(e_old):
            save(p, new)
            touch(p + ".ok")
            return 1
        return 0

    for tid, st, msg, rounds in pmap(write_one, todo, workers):
        results[tid] = (st, msg, rounds)
    bad = [t for t, (st, _, _) in results.items() if st != "OK"]
    fixed = sum(1 for _, (_, _, r) in results.items() if r)
    print("WRITE %d ok, %d repaired, %d failing (%.0fs)"
          % (len(results) - len(bad), fixed, len(bad), time.time() - t0))
    for t in sorted(bad):
        print("  %s %s: %s" % (results[t][0], t, results[t][1][:180]))
    if bad:
        print("Re-run `%s build %s --spec %s --resume` to retry only these, or fix them with an editor and run assemble."
              % (qtool(), shlex.quote(plan_path), shlex.quote(spec or "")))
        return 1

    if not a.no_review and not budget.blown():
        # --resume: survivors of the failed run never went through write_one,
        # so their review must run here or --thorough silently loses them.
        leftovers = leftover_review_items(cs, work, review_results, _picked)
        if leftovers:
            for (c, _why), outcome in zip(leftovers, pmap(review_one, leftovers, workers)):
                review_results[c["id"]] = outcome

    if not a.no_review:
        if review_results:
            print("REVIEW %d risky, %d rewritten"
                  % (len(review_results), sum(review_results.get(c["id"], 0) for c in cs)))
        print("REVIEW %d task(s) judged (%.0fs total)" % (len(review_results), time.time() - t0))

    ns = argparse.Namespace(plan=plan_path, spec=spec, clean=not a.keep_work, allow=allow)
    rc = cmd_assemble(ns)
    if rc == 0:
        print("TIME %.0fs total" % (time.time() - t0))
    return rc


def build_agent_lane(a, plan_path, plan, cs, repo, work, spec, warns, key, src):
    cap, capenv = agent_cap()
    ceiling = handoff.SLOW_AGENT_CAP
    width = max(1, min(ceiling, a.workers or lane_width()))
    k = writer_group_count(len(cs), max(1, min(ceiling, a.workers or cap)))
    shutil.rmtree(os.path.join(work, "briefs"), ignore_errors=True)
    cmap = {c["id"]: c for c in cs}
    parts = cap_groups(partition(cs, k))
    groups = [((g[0]["id"] if len(parts) == len(cs) else "W%02d" % (i + 1)), g) for i, g in enumerate(parts)]
    for gid, g in groups:
        save(os.path.join(work, "briefs", gid + ".md"),
             writer_brief(plan_path, plan, g, cmap, work, spec, repo, a.allow))
    info = json.loads(load(os.path.join(work, "work.json")))
    info["groups"] = {gid: [c["id"] for c in g] for gid, g in groups}
    info["agents"] = k
    save(os.path.join(work, "work.json"), json.dumps(info, indent=1))
    _, n, wave_width = waves_block(cs)
    installed = agent_installed()
    lane = ("LANE agent (no API key found - script-side fan-out unavailable)" if not key
            else "LANE agent (forced)")
    head = [lane,
            "WORK %s" % work,
            ("DISPATCH %d writers, ALL in ONE message" % len(groups) if len(groups) <= width else
             "DISPATCH %d writers in waves of at most %d (send the next wave after the previous one replied)"
             % (len(groups), width)) + " | one subagent per row, the AGENT column names it | description 'plan <ID>'",
            "prompt (verbatim): Read <brief path> and follow it exactly.",
            "WATCH: sleep %d && echo LANE-WATCH" % (
                handoff.lane_policy(handoff.read_mode_stamp())[1] * 60),
            "ID   AGENT                   MODEL        TASKS     BRIEF"]
    rows = dispatch_lines(groups, work, "write", installed)
    tail = ["THEN: %s wait %s" % (qtool(), shlex.quote(plan_path)),
            "THEN: %s review %s" % (qtool(), shlex.quote(plan_path)),
            "THEN: %s assemble %s --clean" % (qtool(), shlex.quote(plan_path))]
    if not capenv:
        tail.append("NOTE subagent cap assumed %d; export ZCODE_MAX_CONCURRENT_SUBAGENTS to confirm it" % cap)
    return report([], warns, "OK contracts: %d tasks | %d waves | max wave width %d | %d writers"
                  % (len(cs), n, wave_width, len(groups)), head + rows + tail)




def task_label(path):
    m = re.search(r"(T\d{2,3})\.md$", os.path.basename(path))
    return m.group(1) if m else None


def lint_file(plan_path, task_path, allow_extra=()):
    plan = load(plan_path)
    cs, errs = parse_contracts(plan)
    tid = task_label(task_path)
    c = next((x for x in (cs or []) if tid and x["id"] == tid), None)
    if c is None:
        return errs + ["no contract matches %s" % os.path.basename(task_path)], [], None
    _, work = load_work(plan_path)
    analyze(cs, None, None)
    allow = list(work.get("allow", [])) + list(allow_extra)
    repo = work.get("repo") or repo_root(plan_path)
    slow_atoms = spec_atoms(work.get("spec"), repo)
    earlier = {f for x in cs if num(x["id"]) < num(c["id"]) for f in x["files"]}
    body = strip_generated(load(task_path))
    mark = task_path + ".asserts"
    prev = None
    if os.path.isfile(mark):
        try:
            prev = int(open(mark, encoding="utf-8").read().strip() or "0")
        except ValueError:
            prev = 0
    e, w = lint_body(c, body, allow, c["id"], repo, earlier, prev, slow_atoms=slow_atoms)
    return e, w, c


def cmd_lint_task(a):
    e, w, c = lint_file(os.path.abspath(a.plan), a.task, a.allow)
    rc = report(e, w, "OK %s" % (c["id"] if c else ""))
    apply_marks(a.task, a.mark, e, w)
    return rc


def cmd_hook_lint(a):
    try:
        data = json.load(sys.stdin)
        path = (data.get("tool_input") or {}).get("file_path") or ""
        m = re.search(r"[\\/]\.work[\\/][^\\/]+[\\/]tasks[\\/]T\d{2,3}\.md$", path)
        if not m:
            return 0
        work = os.path.dirname(os.path.dirname(path))
        info = json.loads(load(os.path.join(work, "work.json")))
        e, w, c = lint_file(info["plan"], path)
        apply_marks(path, "ok", e, w)
        if not e:
            msg = "plan-lint: OK %s%s" % (c["id"], "".join("\nWARN " + x for x in w))
        else:
            msg = "plan-lint: FAIL %d error(s) - fix with Edit (re-linted automatically):\n%s" % (len(e), "\n".join("ERR  " + x for x in e[:25]))
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": msg}}))
    except Exception as ex:  # never break the writer
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": "plan-lint: unavailable (%s) - run LINT with Bash" % ex}}))
    return 0


def done_state(path, mark):
    if not os.path.exists(path):
        return "absent"
    mk = path + "." + mark
    if os.path.exists(mk) and os.stat(mk).st_mtime_ns >= os.stat(path).st_mtime_ns:
        return "done"
    return "not-reviewed" if mark == "rev" else "unlinted-or-failing"


def task_mtime(task_path):
    """Latest mtime of the body and its .fail mark; 0.0 when neither exists."""
    m = 0.0
    for p in (task_path, task_path + ".fail"):
        if os.path.exists(p):
            m = max(m, os.stat(p).st_mtime)
    return m


def task_stuck(task_path, quiet, min_age=45):
    """A pending task is 'stuck' once its body and .fail mark both exist and have not
    changed for min_age seconds of wait time (quiet = seconds since wait observed the
    last change; starts at wait start) - its agent is gone, not just slow."""
    return os.path.exists(task_path) and os.path.exists(task_path + ".fail") and quiet >= min_age


def cmd_wait(a):
    plan_path = os.path.abspath(a.plan)
    work, info = load_work(plan_path)
    if not info:
        return report(["no work.json - run contracts first"], [], "")
    ids = info.get("review", []) if a.review else info.get("tasks", [])
    mark = "rev" if a.review else "ok"
    try:
        min_age = int(os.environ.get("PLAN_TOOL_WAIT_MIN_AGE", "45"))
    except ValueError:
        min_age = 45
    t0 = last = time.time()
    seen = -1
    changed = {}  # task -> (last seen mtime, time the change was observed)
    for t in ids:
        changed[t] = (task_mtime(os.path.join(work, "tasks", t + ".md")), t0)
    while True:
        st = {t: done_state(os.path.join(work, "tasks", t + ".md"), mark) for t in ids}
        ndone = sum(1 for v in st.values() if v == "done")
        if ndone != seen:
            seen, last = ndone, time.time()
        if ndone == len(ids):
            print("DONE %d/%d %s in %.0fs" % (ndone, len(ids), "reviews" if a.review else "tasks", time.time() - t0))
            return 0
        now = time.time()
        elapsed = now - t0
        pend_ids = [t for t, v in st.items() if v != "done"]
        for t in pend_ids:
            m = task_mtime(os.path.join(work, "tasks", t + ".md"))
            if m != changed[t][0]:
                changed[t] = (m, now)
        if pend_ids and all(task_stuck(os.path.join(work, "tasks", t + ".md"), now - changed[t][1], min_age)
                             for t in pend_ids):
            print("PENDING %d/%d after %.0fs (all pending are failing and unchanged for >=%ds) -> %s"
                  % (ndone, len(ids), elapsed, min_age, " ".join("%s:%s" % (t, st[t]) for t in pend_ids)))
            print("If an agent for these IDs is still running, run wait again; otherwise re-dispatch only these IDs.")
            return 1
        if time.time() - t0 > a.timeout or time.time() - last > a.idle:
            pend = ["%s:%s" % (t, v) for t, v in st.items() if v != "done"]
            print("PENDING %d/%d after %.0fs (%s) -> %s" % (ndone, len(ids), time.time() - t0,
                  "timeout" if time.time() - t0 > a.timeout else "no progress for %ds" % a.idle, " ".join(pend)))
            print("If their agents are still running, run wait again; if they returned FAIL or stopped, re-dispatch only these IDs.")
            return 1
        time.sleep(0.5)


def collect_tasks(work):
    tdir = os.path.join(work, "tasks")
    out = {}
    for f in sorted(os.listdir(tdir)) if os.path.isdir(tdir) else []:
        m = re.match(r"^(T\d{2,3})\.md$", f)
        if m:
            out[m.group(1)] = load(os.path.join(tdir, f))
    return out


def cmd_review(a):
    plan_path = os.path.abspath(a.plan)
    plan = load(plan_path)
    work, info = load_work(plan_path)
    cs, errs = parse_contracts(plan)
    if cs is None or not info:
        return report(errs or ["no work.json - run contracts first"], [], "")
    analyze(cs, None, None)
    tasks = collect_tasks(work)
    picked = []
    for c in cs:
        body = tasks.get(c["id"], "")
        why = []
        if a.all:
            why.append("all")
        if c["tier"] == "deep":
            why.append("tier deep")
        if len(body.splitlines()) > 250:
            why.append("long body")
        if len(c["consumes"]) >= 3:
            why.append("consumes %d" % len(c["consumes"]))
        if os.path.exists(os.path.join(work, "tasks", c["id"] + ".md.warn")):
            why.append("lint warnings")
        if why and body:
            picked.append((c, why))
    shutil.rmtree(os.path.join(work, "review-briefs"), ignore_errors=True)
    if not picked:
        info["review"] = []
        save(os.path.join(work, "work.json"), json.dumps(info, indent=1))
        print("NONE - no risky tasks; skip review and run assemble")
        return 0
    k = max(1, min(handoff.SLOW_AGENT_CAP, a.agents or info.get("agents") or agent_cap()[0]))
    size = a.size or max(1, -(-len(picked) // k))  # default: spread over every free slot
    chunks = [[c for c, _ in picked[i:i + size]] for i in range(0, len(picked), size)]
    while len(chunks) > k:
        chunks = [chunks[i] + (chunks[i + 1] if i + 1 < len(chunks) else []) for i in range(0, len(chunks), 2)]
    groups = [("R%02d" % (i + 1), g) for i, g in enumerate(chunks)]
    spec = info.get("spec")
    repo = info.get("repo") or repo_root(plan_path)
    for gid, g in groups:
        save(os.path.join(work, "review-briefs", gid + ".md"), reviewer_brief(plan_path, plan, g, work, spec, repo))
    info["review"] = [c["id"] for c, _ in picked]
    save(os.path.join(work, "work.json"), json.dumps(info, indent=1))
    agent = ("z-plan-reviewer" if agent_installed("z-plan-reviewer")
             else "general-purpose")
    summary = "REVIEW %d tasks: %s" % (len(picked), ", ".join("%s(%s)" % (c["id"], "+".join(w)) for c, w in picked))
    rows = [summary,
            "DISPATCH %d reviewers in ONE message | the `%s` agent | do not name a model; the agent follows the session model | description 'review <ID>'" % (len(groups), agent),
            "prompt (verbatim): Read <brief path> and follow it exactly.",
            "WATCH: sleep %d && echo LANE-WATCH" % (
                handoff.lane_policy(handoff.read_mode_stamp())[1] * 60),
            "ID   MODEL   TASKS     BRIEF"] + dispatch_lines(groups, work, "review")
    rows.append("THEN run: %s wait %s --review" % (qtool(), shlex.quote(plan_path)))
    for r in rows:
        print(r)
    return 0


def render_plan(plan_head, cs, bodies):
    head = plan_head.rstrip() + "\n"
    if "Execution note" not in head:
        head = re.sub(r"^(# .*\n)", lambda m: m.group(1) + "\n" + NOTE + "\n", head, count=1, flags=re.M)
    if not re.search(r"^## Execution Protocol", head, re.M):
        m = re.search(r"^## ", head, re.M)
        head = head[:m.start()] + PROTOCOL + "\n" + head[m.start():] if m else head + "\n" + PROTOCOL
    if not re.search(r"^## File Structure", head, re.M):
        dirs = {}
        for c in cs:
            for f in c["files"]:
                d, b = os.path.split(f)
                dirs.setdefault(d, {}).setdefault(b, []).append(c["id"])
        fs = "## File Structure\n\n" + "\n".join("- `%s/` \u2014 %s" % (d or ".", ", ".join(
            "%s (%s)" % (b, ", ".join(t)) for b, t in fl.items())) for d, fl in dirs.items()) + "\n\n"
        m = re.search(r"^## Contracts", head, re.M)
        head = head[:m.start()] + fs + head[m.start():]
    block, n, width = waves_block(cs)
    wv = WAVES_OPEN + "\n" + block + "\n" + WAVES_CLOSE
    if WAVES_OPEN in head:
        head = re.sub(re.escape(WAVES_OPEN) + r".*?(" + re.escape(WAVES_CLOSE) + r"|\Z)", lambda m: wv, head, count=1, flags=re.S)
    else:
        head = head.rstrip() + "\n\n" + wv + "\n"
    tasks = "\n---\n\n".join(render_task(c, bodies[c["id"]]) for c in cs)
    return head.rstrip() + "\n\n" + TASKS_MARK + "\n\n" + tasks, n, width


def full_check(plan_path, plan, cs, bodies, spec, allow):
    repo = repo_root(plan_path)
    slow_atoms = spec_atoms(spec, repo)
    errs, warns = analyze(cs, spec, repo)
    if errs:
        return errs, warns
    for c in cs:
        if c["id"] not in bodies:
            errs.append("%s: task body missing" % c["id"])
            continue
        earlier = {f for x in cs if num(x["id"]) < num(c["id"]) for f in x["files"]}
        e, w = lint_body(c, bodies[c["id"]], allow, c["id"], repo, earlier, slow_atoms=slow_atoms)
        errs += e
        warns += w
    ids = {c["id"] for c in cs}
    errs += ["%s: task body has no contract" % t for t in sorted(set(bodies) - ids)]
    head = plan.split(TASKS_MARK, 1)[0]
    errs += scan(head, allow, "header", skip_contracts=True)
    return errs, warns


def cmd_assemble(a):
    plan_path = os.path.abspath(a.plan)
    plan = load(plan_path)
    work, info = load_work(plan_path)
    cs, errs = parse_contracts(plan)
    if cs is None:
        return report(errs, [], "")
    bodies = {t: strip_generated(x) for t, x in collect_tasks(work).items()}
    spec = a.spec or info.get("spec")
    allow = list(info.get("allow", [])) + a.allow
    e2, warns = full_check(plan_path, plan, cs, bodies, spec, allow)
    if errs + e2:
        return report(errs + e2, warns, "")
    head = re.split(r"^" + re.escape(TASKS_MARK) + r"\s*$", plan, maxsplit=1, flags=re.M)[0]
    head = re.sub(re.escape(WAVES_OPEN) + r".*?" + re.escape(WAVES_CLOSE) + r"\s*", "", head, flags=re.S)
    out, n, width = render_plan(head, cs, bodies)
    save(plan_path, out)
    if a.clean:
        shutil.rmtree(work, ignore_errors=True)
        parent = os.path.dirname(work)
        if os.path.isdir(parent) and not os.listdir(parent):
            os.rmdir(parent)
    return report([], warns, "OK assembled %d tasks -> %s | %d waves | max wave width %d%s"
                  % (len(cs), plan_path, n, width, " | workdir removed" if a.clean else ""))


def cmd_check(a):
    plan_path = os.path.abspath(a.plan)
    if slow_mode(repo_root(plan_path)):
        return report(["mode stamp is slow: the inline path is not taken - "
                       "write the contracts and run build"], [], "")
    plan = load(plan_path)
    cs, errs = parse_contracts(plan)
    if cs is None:
        return report(errs, [], "")
    lines = plan.splitlines(True)
    first = next((i for i, l in enumerate(lines) if TASK_HEAD.match(l) or l.strip() == TASKS_MARK), len(lines))
    head, rest = "".join(lines[:first]), "".join(lines[first:])
    bodies, cur = {}, None
    for l in rest.splitlines(True):
        m = TASK_HEAD.match(l)
        if m:
            cur = m.group(1)
            bodies[cur] = ""
        if cur:
            bodies[cur] += l
    bodies = {k: strip_generated(v) for k, v in bodies.items()}
    e2, warns = full_check(plan_path, plan, cs, bodies, a.spec, a.allow)
    if errs + e2:
        return report(errs + e2, warns, "")
    head = re.sub(re.escape(WAVES_OPEN) + r".*?" + re.escape(WAVES_CLOSE) + r"\s*", "", head, flags=re.S)
    out, n, width = render_plan(head, cs, bodies)
    save(plan_path, out)
    extra_lines = []
    # A passing check under a FAST chain advances into z-dev-team here, so
    # the model never needs a separate handoff.py next call. Not FAST, or a
    # failing check: the output stays exactly as it was.
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from handoff import advance_block, _chain_is_fast, _sibling_scripts
    if _chain_is_fast():
        seen = ["z-writing-plans"]
        try:
            with open(os.path.join(repo_root(plan_path), ".brainstorm", "drafts",
                                   "chain.json"), encoding="utf-8") as fh:
                chain_next = json.load(fh).get("next") or []
        except (OSError, ValueError):
            chain_next = []
        if "z-brainstorming" in chain_next:
            seen.insert(0, "z-brainstorming")
        sibling = _sibling_scripts(
            os.path.dirname(os.path.abspath(__file__)), "z-dev-team")
        extra_lines = advance_block(
            "z-writing-plans", "plan-ready", seen=seen, extra=(
                "FAST chain: skip z-dev-team's open. Run python3 %s start %s "
                "in the same turn; init reads the fast chain itself. "
                "Read z-dev-team/SKILL.md for the dispatch protocol first."
                % (os.path.join(sibling, "devteam.py"), plan_path)))
    return report([], warns, "OK plan: %d tasks | %d waves | max wave width %d -> %s"
                  % (len(cs), n, width, plan_path), extra_lines)



# ------------------------------------------------------------------ contracts (validate / agent lane)
def cmd_contracts(a):
    plan_path = os.path.abspath(a.plan)
    spec = os.path.abspath(a.spec) if a.spec else None
    plan, cs, repo, errs, warns = prepare(plan_path, spec, a.allow)
    if errs:
        return report(errs, warns, "")
    work = default_work(plan_path)
    os.makedirs(os.path.join(work, "tasks"), exist_ok=True)
    save(os.path.join(work, "work.json"), json.dumps({
        "plan": plan_path, "spec": spec, "repo": repo, "allow": a.allow,
        "tasks": [c["id"] for c in cs], "review": []}, indent=1))
    key, _, _, _ = find_credentials()
    ns = argparse.Namespace(workers=a.workers, allow=a.allow)
    return build_agent_lane(ns, plan_path, plan, cs, repo, work, spec, warns, key, "")


# ------------------------------------------------------------------ brief (replaces Phase 0)
STACK_MARKS = {"pyproject.toml": "python", "setup.py": "python", "requirements.txt": "python",
    "package.json": "node", "go.mod": "go", "Cargo.toml": "rust", "pom.xml": "java/maven",
    "build.gradle": "java/gradle", "build.gradle.kts": "kotlin/gradle", "Gemfile": "ruby",
    "composer.json": "php", "mix.exs": "elixir", "CMakeLists.txt": "c/c++", "Makefile": "make",
    "deno.json": "deno", "pubspec.yaml": "dart"}
SKIP_RE = re.compile(r"(^|/)(node_modules|vendor|dist|build|\.venv|venv|__pycache__|target|\.next|\.git)/"
                     r"|\.(lock|min\.js|map|png|jpg|jpeg|gif|svg|ico|pdf|woff2?|ttf|zip|gz)$")
TEST_RE = re.compile(r"(^|/)(tests?|__tests__|spec)/|(_test|\.test|\.spec|test_)[^/]*$")


DOC_EXT = re.compile(r"\.(md|markdown|rst|txt|adoc|csv|json|ya?ml|lock)$", re.I)


def pick_patterns(files, repo, spec_text, limit=4, exclude=()):
    """Rank existing CODE files as pattern exemplars for the spec."""
    toks = {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9_]{3,}", spec_text or "")}
    skip = {norm_path(x) for x in exclude}
    recent = []
    for l in sh(["git", "log", "-n", "40", "--name-only", "--pretty=format:"], repo).splitlines():
        if l.strip() and l not in recent:
            recent.append(l)
    rank = {f: i for i, f in enumerate(recent)}
    scored = []
    cands = []
    for f in files:
        if SKIP_RE.search(f) or norm_path(f) in skip or not os.path.isfile(os.path.join(repo, f)):
            continue
        if DOC_EXT.search(f) or f.startswith("docs/"):
            continue
        base = os.path.basename(f).lower()
        s = 0.0
        s += 3.0 if TEST_RE.search(f) else 0.0
        if f in rank:
            s += 2.5 * (1.0 - rank[f] / max(1, len(recent)))
        hits = sum(1 for t in toks if t in base or t in f.lower())
        s += min(4.0, 1.2 * hits)
        if s <= 1.5:
            continue  # the size check below can only lower the score: skip the full read
        cands.append((f, s))

    def read_len(f):
        try:
            return len(load(os.path.join(repo, f)).splitlines())
        except Exception:
            return None

    counts = pmap(read_len, [f for f, _ in cands], workers_cap())
    for (f, s), n in zip(cands, counts):
        if n is None:
            continue
        if n < 5 or n > 400:
            s -= 2.0
        if s > 1.5:
            scored.append((s, f))
    scored.sort(reverse=True)
    out, seen_test = [], False
    for _, f in scored:
        istest = bool(TEST_RE.search(f))
        if istest and seen_test and len(out) >= 2:
            continue
        seen_test = seen_test or istest
        out.append(f)
        if len(out) >= limit:
            break
    return out


def cmd_brief(a):
    out = []
    try:
        cwd = os.getcwd()
        repo = repo_root(cwd)
        harness, hev = detect_harness()
        key, base, proto, src = find_credentials()
        args = a.rest or []
        spec = next((x for x in args if not x.startswith("--") and os.path.isfile(x)), None)
        spec_abs = os.path.abspath(spec) if spec else None
        out.append("date %s | cwd %s | repo %s" % (time.strftime("%Y-%m-%d"), cwd, repo))
        out.append("TOOL: %s" % qtool())
        out.append("harness: %s (%s)" % (harness, hev))
        if key:
            out.append("lane: api | %s | %s | key %s | writers %d (script-side, no subagents)"
                       % (proto, base, src, workers_cap()))
        else:
            cap, capenv = agent_cap()
            out.append("lane: agent | no API key (checked %s) | subagent cap %s -> run `%s doctor`"
                       % (KEY_ENV[0] + "..", "%d%s" % (cap, "" if capenv else " assumed"), qtool()))
        light_m, light_e = model_for("light")
        std_m, std_e = model_for("std")
        deep_m, deep_e = model_for("deep")
        out.append("models: light=%s/%s std=%s/%s deep=%s/%s" % (
            light_m, light_e, std_m, std_e, deep_m, deep_e))
        if "--thorough" in args:
            out.append("mode: THOROUGH -> review every task")
        # read-only recon probes: each independent read becomes a zero-argument
        # step with its exact original body, then one concurrent run_recon call
        def recon_branch():
            return sh(["git", "rev-parse", "--abbrev-ref", "HEAD"], repo).strip()

        def recon_files():
            files = sh(["git", "ls-files"], repo).splitlines()
            if not files:
                for root, dirs, fs in os.walk(repo):
                    dirs[:] = [d for d in dirs if not d.startswith(".") and d not in
                               ("node_modules", "venv", ".venv", "dist", "build", "__pycache__", "target")]
                    files += [os.path.relpath(os.path.join(root, f), repo) for f in fs]
                    if len(files) > 20000:
                        break
            return files

        def recon_dirty():
            return len(sh(["git", "status", "--porcelain"], repo).splitlines())

        def recon_plan_count():
            plans = os.path.join(repo, "docs", "plans")
            return len([f for f in os.listdir(plans) if f.endswith(".md")]) if os.path.isdir(plans) else 0

        def recon_found():
            return [f for f in STACK_MARKS if os.path.isfile(os.path.join(repo, f))]

        def recon_pkg_tests():
            tests = []
            pj = os.path.join(repo, "package.json")
            if os.path.isfile(pj):
                try:
                    scr = json.loads(load(pj)).get("scripts", {})
                    tests += ["npm run %s -> %s" % (k, v) for k, v in scr.items()
                              if re.search(r"test|lint|check|typecheck", k)][:6]
                except ValueError:
                    pass
            return tests

        def recon_pytest():
            pp = os.path.join(repo, "pyproject.toml")
            return os.path.isfile(pp) and "pytest" in load(pp)

        def recon_conventions():
            conv = []
            for md in ("AGENTS.md", "CLAUDE.md", ".zcode/AGENTS.md", ".claude/CLAUDE.md"):
                p = os.path.join(repo, md)
                if os.path.isfile(p):
                    conv.append((md, load(p).splitlines()))
            return conv

        def recon_spec_lines():
            return load(spec_abs).splitlines() if spec_abs else None

        steps = [
            ("branch", recon_branch),
            ("files", recon_files),
            ("dirty", recon_dirty),
            ("plan_count", recon_plan_count),
            ("found", recon_found),
            ("pkg_tests", recon_pkg_tests),
            ("pytest", recon_pytest),
            ("conventions", recon_conventions),
            ("spec_lines", recon_spec_lines),
        ]
        recon = run_recon(steps)
        out.append("git: branch %s | %d dirty | %d files"
                   % (recon["branch"] or "-", recon["dirty"], len(recon["files"])))
        out.append("plan path: docs/plans/%s-<feature>.md (%d existing)"
                   % (time.strftime("%Y-%m-%d"), recon["plan_count"]))
        out.append("stack: %s | markers: %s" % (", ".join(sorted({STACK_MARKS[f] for f in recon["found"]})) or "?",
                                                ", ".join(recon["found"]) or "-"))
        tests = list(recon["pkg_tests"])
        if recon["pytest"]:
            tests.append("pytest (pyproject.toml)")
        if any(STACK_MARKS[f] == "go" for f in recon["found"]):
            tests.append("go test ./...")
        if any(STACK_MARKS[f] == "rust" for f in recon["found"]):
            tests.append("cargo test")
        if tests:
            out.append("test/check cmds: " + " ; ".join(tests))
        for md, md_lines in recon["conventions"]:
            out.append("conventions %s (%d lines) - copy binding rules into Global Constraints:" % (md, len(md_lines)))
            out.append("  " + "\n  ".join(md_lines[:60]))
        if not recon["conventions"]:
            out.append("conventions file: none")
        dirs = {}
        for f in recon["files"]:
            d = f.split("/", 1)[0] if "/" in f else "."
            dirs[d] = dirs.get(d, 0) + 1
        out.append("top-level: " + ", ".join("%s(%d)" % (d, n) for d, n in sorted(dirs.items(), key=lambda x: -x[1])[:25]))
        shown = [f for f in recon["files"] if not SKIP_RE.search(f)]
        out.append("files (%d of %d):" % (min(250, len(shown)), len(recon["files"])))
        out.append("  " + "\n  ".join(shown[:250]))
        spec_text = ""
        if spec_abs:
            sl = recon["spec_lines"]
            spec_text = "\n".join(sl)
            rel = os.path.relpath(spec_abs, repo)
            heads = [(i + 1, l.strip()) for i, l in enumerate(sl) if re.match(r"^#{1,6}\s", l)]
            out.append("")
            out.append("=== SPEC %s (%d lines) - heading map for `Spec: L<a>-L<b>` ===" % (rel, len(sl)))
            for j, (ln, h) in enumerate(heads[:100]):
                end = heads[j + 1][0] - 1 if j + 1 < len(heads) else len(sl)
                out.append("  L%d-%d %s" % (ln, end, h[:90]))
            cut = a.spec_lines
            out.append("")
            out.append("=== SPEC BODY (numbered; do NOT re-read this file) ===")
            out.append(numbered(spec_abs, 1, min(cut, len(sl))) or "")
            if len(sl) > cut:
                out.append("  ... %d more lines - read `%s` from L%d if a contract needs them" % (len(sl) - cut, rel, cut + 1))
        ex = [os.path.relpath(spec_abs, repo)] if spec_abs else []
        pats = pick_patterns(shown, repo, spec_text, a.patterns, ex)
        if pats:
            inl, refs = inline_files(pats, repo, budget_lines=a.pattern_lines, per_file=300)
            out.append("")
            out.append("=== PATTERN FILES (auto-selected; imports, test framework, naming) ===")
            out += inl or ["  (all candidates too large: %s)" % ", ".join(refs)]
            if inl and refs:
                out.append("  not inlined: " + ", ".join(refs))
        out.append("")
        out.append("NEXT: write the Contracts file, then run: %s build <plan> --spec %s"
                   % (qtool(), shlex.quote(spec or "<spec>")))
    except Exception as ex:
        out.append("brief partial: %s: %s" % (type(ex).__name__, ex))
    print("\n".join(out))
    return 0


# ------------------------------------------------------------------ doctor
def mask(k):
    return (k[:6] + "..." + k[-4:]) if k and len(k) > 14 else ("set" if k else "-")


def cmd_doctor(a):
    harness, hev = detect_harness()
    key, base, proto, src = find_credentials()
    cap, capenv = agent_cap()
    print("harness   : %s (%s)" % (harness, hev))
    print("python    : %s" % sys.version.split()[0])
    print("tool      : %s" % qtool())
    print("api key   : %s (%s)" % (mask(key), src))
    print("base url  : %s" % base)
    print("protocol  : %s" % proto)
    # The same selection the api lane makes, PLAN_MODEL_* overrides included.
    lanes = {tier: model_for(tier)[0] for tier in ("light", "std", "deep")}
    print("models    : light=%s/%s  std=%s/%s  deep=%s/%s" % (
        lanes["light"], GLM["light"][1], lanes["std"], GLM["std"][1],
        lanes["deep"], GLM["deep"][1]))
    print("workers   : %d (script-side threads; PLAN_MAX_WORKERS to change)" % workers_cap())
    print("agent cap : %d%s" % (cap, " (%s)" % capenv if capenv else " assumed - agent lane only"))
    print("lane      : %s" % ("api - one tool call fans out %d writers" % workers_cap() if key
                              else "agent - no key; falls back to subagent dispatch"))
    if not key:
        print("")
        if flash_pin.http_provider() == "deepseek":
            print("To enable the api lane, export one of: DEEPSEEK_API_KEY, DEEPSEEK_KEY")
            print("  export DEEPSEEK_API_KEY=<your DeepSeek key>")
            print("  export DEEPSEEK_BASE_URL=%s   # optional, this is the default"
                  % flash_pin.DEEPSEEK_BASE)
        else:
            print("To enable the api lane, export one of: %s" % ", ".join(KEY_ENV[:5]))
            print("  export ZAI_API_KEY=<your GLM Coding Plan key>")
            print("  export ZAI_BASE_URL=%s   # optional, this is the default" % DEFAULT_BASE)
        return 1
    if not a.ping:
        print("\nRun with --ping to send a 1-token probe to the endpoint.")
        return 0
    cfg = {"key": key, "base": base, "protocol": proto}
    t0 = time.time()
    txt, err = call_model(cfg, ["You reply with one word."], "Reply with the single word: ready",
                          "light", Budget(limit=1), max_tokens=64, timeout=90)
    if err:
        print("ping      : FAIL %s" % err)
        return 1
    print("ping      : OK %.1fs -> %r" % (time.time() - t0, txt[:40]))
    return 0


# ------------------------------------------------------------------ setup
WRITER_AGENTS = ("z-plan-task-writer", "z-plan-task-writer-deep", "z-plan-reviewer")


def cmd_setup(a):
    home = os.path.expanduser("~")
    # The agents/ files carry final ZCode frontmatter and are the single
    # source of truth: install all three by plain copy, like install-zcode.sh.
    agents_src = ref_path("agents")
    if not os.path.isdir(agents_src):
        print("ERR  %s not found; run setup from the skill tree" % agents_src)
        return 1
    targets = [(os.path.join(home, ".zcode", "agents", n + ".md"),
                flash_pin.stamp_agent(load(os.path.join(agents_src, n + ".md")), home=home))
               for n in WRITER_AGENTS]
    changes = []
    for path, text in targets:
        if not os.path.exists(path) or load(path) != text:
            changes.append("write subagent %s" % path)
    key, base, proto, src = find_credentials()
    print("harness: zcode | api key: %s (%s)" % (mask(key), src))
    if not changes:
        print("OK setup already complete")
    else:
        print(("APPLY" if a.apply else "DRY-RUN") + ":")
        for c in changes:
            print("  - " + c)
    if changes and a.apply:
        for path, text in targets:
            save(path, text)
        print("OK written")
    elif changes:
        print("Re-run with --apply to write them.")
    print("")
    print("Fastest lane (recommended) - script-side fan-out, no subagents:")
    if flash_pin.http_provider() == "deepseek":
        print("  export DEEPSEEK_API_KEY=<DeepSeek key>")
        print("  export DEEPSEEK_BASE_URL=%s" % flash_pin.DEEPSEEK_BASE)
    else:
        print("  export ZAI_API_KEY=<GLM Coding Plan key>")
        print("  export ZAI_BASE_URL=%s" % DEFAULT_BASE)
    print("ZCode runs foreground subagents in parallel; the agent lane works without extra flags.")
    print("Verify with: %s doctor --ping" % qtool())
    return 0


# ------------------------------------------------------------------ main
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    sub.required = True

    def common(p):
        p.add_argument("--allow", action="append", default=[], help="exempt a scan hit, e.g. TODO")
        return p

    p = sub.add_parser("brief")
    p.add_argument("rest", nargs=argparse.REMAINDER)
    p.add_argument("--spec-lines", type=int, default=900)
    p.add_argument("--patterns", type=int, default=4)
    p.add_argument("--pattern-lines", type=int, default=700)
    p.set_defaults(fn=cmd_brief)

    p = common(sub.add_parser("build"))
    p.add_argument("plan"); p.add_argument("--spec")
    p.add_argument("--lane", choices=["auto", "api", "agent"], default="auto")
    p.add_argument("--workers", type=int)
    p.add_argument("--repairs", type=int, default=None,
                   help="writer repair rounds (default 2; 3 under a slow mode stamp)")
    p.add_argument("--max-tokens", type=int, default=16000)
    p.add_argument("--thorough", action="store_true", help="review every task, not only risky ones")
    p.add_argument("--no-split", action="store_true", help="do not propose splits for wide contracts")
    p.add_argument("--no-review", action="store_true")
    p.add_argument("--resume", action="store_true", help="skip tasks that already lint OK")
    p.add_argument("--keep-work", action="store_true")
    p.set_defaults(fn=cmd_build)

    p = common(sub.add_parser("contracts"))
    p.add_argument("plan"); p.add_argument("--spec"); p.add_argument("--workers", type=int)
    p.set_defaults(fn=cmd_contracts)

    p = common(sub.add_parser("lint-task"))
    p.add_argument("plan"); p.add_argument("task")
    p.add_argument("--mark", default="ok", choices=["ok", "rev"]); p.set_defaults(fn=cmd_lint_task)

    p = sub.add_parser("hook-lint"); p.set_defaults(fn=cmd_hook_lint)

    p = sub.add_parser("wait"); p.add_argument("plan"); p.add_argument("--review", action="store_true")
    p.add_argument("--timeout", type=int, default=900); p.add_argument("--idle", type=int, default=300)
    p.set_defaults(fn=cmd_wait)

    p = sub.add_parser("review"); p.add_argument("plan"); p.add_argument("--all", action="store_true")
    p.add_argument("--size", type=int); p.add_argument("--agents", type=int); p.set_defaults(fn=cmd_review)

    p = common(sub.add_parser("assemble")); p.add_argument("plan"); p.add_argument("--spec")
    p.add_argument("--clean", action="store_true"); p.set_defaults(fn=cmd_assemble)

    p = common(sub.add_parser("check")); p.add_argument("plan"); p.add_argument("--spec")
    p.set_defaults(fn=cmd_check)

    p = sub.add_parser("doctor"); p.add_argument("--ping", action="store_true"); p.set_defaults(fn=cmd_doctor)

    p = sub.add_parser("setup")
    p.add_argument("--apply", action="store_true"); p.set_defaults(fn=cmd_setup)

    a = ap.parse_args(argv)
    try:
        return a.fn(a)
    except KeyboardInterrupt:
        print("ERR  interrupted")
        return 1
    except OSError as e:
        print("ERR  %s" % e)
        return 1


def fence_mask(lines):
    """True for each line lexically inside (or opening/closing) a ``` / ~~~ fence,
    length-threshold aware like code_blocks(); an unterminated fence marks every
    following line as inside, so it is never scanned or heading-checked twice."""
    mask, open_n = [], 0
    for l in lines:
        m = re.match(r"^\s*(`{3,}|~{3,})(.*)$", l)
        if open_n:
            mask.append(True)
            if m and len(m.group(1)) >= open_n and not m.group(2).strip():
                open_n = 0
            continue
        mask.append(bool(m))
        if m:
            open_n = len(m.group(1))
    return mask


def commit_errors(blocks, label):
    """Flag `git commit -a/--all` and a `git commit` with no earlier `git add` in the
    body's shell code blocks (a prose mention of a commit is not checked)."""
    errs, added = [], False
    for info, src, line in blocks:
        lang = (info.lower().split() or [""])[0]
        if lang not in SHELL_LANGS:
            continue
        for l in src.splitlines():
            for seg in re.split(r"\s*(?:&&|;|\|\|?)\s*", l.strip()):
                if seg.startswith("git add"):
                    added = True
                elif seg.startswith("git commit"):
                    try:
                        toks = shlex.split(seg)[2:]
                    except ValueError:
                        toks = seg.split()[2:]
                    if "--all" in toks or any(COMMIT_ALL.match(t) for t in toks):
                        errs.append("%s: `%s` stages every tracked change - drop -a/--all and `git add` the Files paths" % (label, seg.strip()[:80]))
                    if not added:
                        errs.append("%s: `git commit` has no earlier `git add` of the Files paths" % label)
                        added = True
    return errs


def allow_hit(hit, allow):
    """True when an --allow entry exempts `hit`: `re:<pattern>` must match the whole hit,
    any other entry is a case-insensitive stem (`subagent` also exempts `subagents`)."""
    low = hit.lower()
    for a in allow:
        if a.startswith("re:"):
            try:
                if re.fullmatch(a[3:], hit, re.I):
                    return True
            except re.error:
                continue
        elif a and low.startswith(a.lower()):
            return True
    return False


def apply_marks(task_path, mark, errs, warns):
    """Shared by lint-task and hook-lint: .fail on error, .warn on a clean-but-warned
    lint, .asserts armed the first time a body lints clean (like write_one), and a
    stale .warn/.fail is removed as soon as it no longer applies."""
    fail_path, warn_path = task_path + ".fail", task_path + ".warn"
    if errs:
        with open(fail_path, "w") as f:
            f.write("\n".join(errs))
        return
    if os.path.exists(fail_path):
        os.remove(fail_path)
    touch(task_path + "." + mark)
    asserts_path = task_path + ".asserts"
    if not os.path.exists(asserts_path):
        save(asserts_path, str(assert_count(strip_generated(load(task_path)))))
    if warns:
        with open(warn_path, "w") as f:
            f.write("\n".join(warns))
    elif os.path.exists(warn_path):
        os.remove(warn_path)


if __name__ == "__main__":
    sys.exit(main())
