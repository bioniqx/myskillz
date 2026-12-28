---
name: z-brainstorming
description: "Use this before ANY creative work, or when the user says FAST or SLOW (che do FAST, che do chat luong). Creating features, building components, adding functionality, choosing a library or architecture, or modifying behavior. Turns intent into an approved design, or in FAST into one slice plan and a z-dev-team run that codes until done without another question. Preloaded repo context, up to 3 parallel lanes (default 2) across the codebase AND live web (current docs, releases, best practices), cited evidence, one approval gate before implementation unless FAST or SLOW is on. Routes misrouted requests to the matching z-* sibling, borrows sibling agents as lanes, and calls any z-* skill in the folder, combining several when a task spans domains. Tuned for the session model, any tier. Do NOT use when the design or plan is settled or the user asks for direct implementation - go straight to z-writing-plans (approved design in hand) or z-dev-team (plan in hand); a trivial one-touch edit needs no design at all."
when_to_use: "Use for: 'build/add/implement X', 'how should we design or architect X', picking the best current approach, library, framework, or service for something we will build, new projects or subsystems, refactors that change interfaces, 'can we / is it possible' feasibility spikes, and FAST / SLOW / che do FAST / che do chat luong / design and build straight through, and a design that must apply other z-* skills (style, motion, framework or guideline skills, combined several at once). Not for: writing a plan from an approved design (z-writing-plans), implementing a settled plan (z-dev-team), or trivial edits with no design choice."
allowed-tools:
  - Bash(sh *context.sh*)
  - Bash(sh *start-server.sh*)
  - Bash(sh *stop-server.sh*)
  - Bash(python3 *check.py*)
  - Bash(python3 *decide.py*)
  - Bash(python3 *handoff.py*)
  - Bash(python3 *skills.py*)
  - Bash(python3 *ask.py*)
  - Bash(python3 *arena.py*)
  - Bash(kill -0:*)
  - Agent
  - Read
  - Grep
  - Glob
  - WebSearch
  - WebFetch
metadata:
  models: glm-5.3-flash | deepseek-flash | glm-5.3 | glm-5.4 | deepseek-v4-pro | claude-sonnet-5.5
  harness: zcode | dsh
---

# Brainstorming → Approved Design

FAST is the default: read what the request touches, decide every open choice
yourself, build, commit. SLOW decides the same way, with lanes, a z-arena
decision check, and only the QC that check does not cover. Lower rule number wins a conflict. `MODE fast` and `MODE slow` do not
ask: their `PACE` NEXT replaces that gate and every approval step below.

## Mode — before round 1

The first round-1 call is one command. It runs route,
`sh <Base directory>/scripts/context.sh`, and `ask.py mode`. Do not run
those three yourself, and do not launch a lane in that message.

```bash
H=; for d in "<base dir>" ~/.zcode/skills/z-brainstorming .zcode/skills/z-brainstorming .agents/skills/z-brainstorming ~/.agents/skills/z-brainstorming; do [ -f "$d/scripts/handoff.py" ] && H=$d/scripts/handoff.py && break; done; [ -n "$H" ] || { echo "z-brainstorming: handoff.py not found"; exit 1; }
python3 "$H" open --self z-brainstorming <<'EOF'
<user request. A FROM-LINE stays first.>
EOF
```

`<base dir>` is the "Base directory for this skill" line. The heredoc is the
user request. Empty stdin does not route. Follow the last `NEXT:` line.
`PACE: direct`, `PACE: short`, `PACE: fast`, and `PACE: slow` replace every
later section.

- `OPEN: routed` → follow `HANDOFF` or `STOP`. Do not design.
- `MODE fast` (the default; `PACE: direct` and `PACE: short` are FAST with no
  MODE line) → follow that PACE NEXT. Nobody is asked in FAST: a question
  costs a human turn the run cannot spend for itself. A wish is a request to
  build, and a design choice the request leaves open is yours. Read what the
  request touches, weigh two or three options, take the best one, and state
  the pick and its assumptions in one line each. A money, auth or legal risk
  takes the safest option that still delivers and is named in the final
  report. On the default branch, cut a working branch first: `fast-done`
  commits there and never pushes. The only stops, one line each: a second
  dirty-checkout refusal after one stash, agents installed this session, an
  irreversible action. The lane-and-approval sections below are background
  under FAST, never a gate.
- `MODE slow` → follow that `NEXT` and do not take the FAST branch. The default is FAST; SLOW starts only on a directive (`SLOW mode.` at the head of a message, or `Chuyển sang SLOW mode đi`), never on a mention such as a question or complaint about SLOW. Under SLOW nobody is asked: quality first, the decision is validated in a small z-arena bracket (2-7 opponents, default 6, run as a parallel background branch; `arena-slow.md`) before implementation and the later duplicate QC passes are skipped, and `handoff.py slow-done` commits the paths this task changed; the summary table stays in the chat.

A later message that directs FAST or SLOW is a new `ask.py mode` on that
message. The script stores the choice with the session id in
`.brainstorm/drafts/mode.json`. A SLOW choice never crosses into another
session and expires after six hours; the prelude prints `NOTE:` when it drops one.

## Hard rules (the rest of this file is detail)

1. No code, scaffold or file write outside `.brainstorm/drafts/` until
   `check.py approve --asked design` prints `RESULT approve yes`. The
   stdin is the human reply, or the AUTO block of the FAST pick inside `open`.
   Under SLOW the approval is `ask.py chain` printing `RESULT approve yes` after `arena.py result` validated the decision where the NEXT line starts the chain; a `Width direct` or `Width short` NEXT line orders the edit itself and starts no chain.
   PACE fast is the other exception: write `dev-team/plan.md` and run the printed `devteam.py start`. Do not wait for approve, and do not run `check.py send` on that plan.
   PACE direct and PACE short are FAST too: their NEXT line is the approval;
   implement and end with `fast-done`.
2. Line 1 of every message you show is `Path: <Spike|Bounded|Architectural> — reason`,
   `Path unchanged: <path>`, or the hand-off line. Run `check.py send` on
   the draft first; repair every FAIL and re-run, and never show a FAIL (R14). PACE fast has no design draft, so send is not required.
3. Round 1 is ONE message containing everything nameable, opened with
   `Round 1: N calls in this message`. The first round-1 call already ran:
   `open` printed route, context, and mode. `HANDOFF` or `STOP` is binding:
   follow its `NEXT:` line, do not design.
   `STAY` means you classify the path. `GUARD` lines bind the whole task.
4. Never cite a path:line, URL, date, version or quote you did not see
   in a tool result in this session. `check.py send` re-checks the draft;
   a line you cannot prove is labelled unverified or deleted.
5. Run `check.py intake` on lane output before any of it enters the
   draft. `check.py close` breaks and scores on non-SLOW paces; under SLOW
   the z-arena certificate is the decision gate. `check.py send` is the
   next tool in that same wake, after the pick is known (R14).
6. Under SLOW nobody is asked (R6): an unsettled point gets one more lane
   or a decided default written into the spec's Assumptions and the summary.
7. The main thread renders the DECISION line and does not choose an
   approach. Lane rules live only in the agent file; the dispatch prompt
   is the R11 slice and nothing else.
8. Hidden complexity upgrades the path; nothing downgrades.

## Live context (inside the first round-1 call)

`open` already ran `sh <Base directory>/scripts/context.sh`. Trust the
`=== PRELUDE ===` block. If this request already has an `OPEN:` line
above, do not run `open` again.

Trust this block. Never re-run `ls`, `find`, `git status`, or `cat` on
manifests. Reference files live in `skill_dir` — installed at
`~/.zcode/skills/z-brainstorming/`; read by absolute path.

## R0 — The gate

Do not write code, scaffold, run an implementation skill, or touch any
file outside `.brainstorm/drafts/` until you have told your human
partner what you intend and `check.py approve --asked design` printed
`RESULT approve yes` on their reply. Every task, every path. The script
rejects soft agreement; do not overrule it. PACE fast writes
`dev-team/plan.md` and runs `devteam.py start` without that approval,
and PACE direct and PACE short implement without it. Under FAST an open design
choice is decided (Mode), never put to the user.
The one exception is the visual companion, after the user accepts it:
its screens go to `screen_dir` under `.brainstorm/brainstorm/`.
Parallel work is read-only: exploration, research, drafting, review
(a sibling lane's own report file under `dev-team/`, R11, is
not implementation).
Ceremony scales with the task; R0 never does.

## R1 — Classify; open your first message with it

Triage before the Path line. `open` already routed. `HANDOFF` or `STOP`
is binding: the line you show is `Not a design task - handing to <skill>
because <reason>` (it replaces the Path line), then do what `NEXT:` says,
and do not design. `STAY` means the script saw nothing more specific;
classify the path below. A mixed
request hands off the first step only. At a real exit (R13), run
`handoff.py next --self z-brainstorming --event <event>` with an event
from the `EXITS` line, and only when the user wants that next job.
When a later step is a job this skill does not do, run
`handoff.py call --self z-brainstorming --to <skill>` and follow `NEXT:`.
When the task needs what other skills know, run
`python3 <skill_dir>/scripts/skills.py pick` then `call --to <a,b,c>` with
the request on stdin: any `z-*` skill in the folder - UI, game design, game
dev, psychology, Vercel, standalone - several combined. `pick` prints a
`COMBO:` line naming up to three skills on distinct parts of the request
(`skill-lanes.md`).

Hand-off guards: routing is not implementation, so R0 stands. At most 3
skills; the script enforces the cap and a cycle. Subagents never run
`handoff.py`; a skill lane reads only the one skill its prompt names.
A path upgrade that reveals a sibling stops and routes. Sibling
not installed: `NEXT:` names the file; if that file is missing, say
`sh install-zcode.sh` and continue here only when the task is design-shaped.

First line: `Path: <Spike|Bounded|Architectural> — <one-line reason>`.
Hidden complexity found mid-task upgrades the path (stop, say so).
Nothing downgrades. In doubt, go heavier. Under FAST an upgrade is not a
stop: say it in one line and take the PACE fast route in the same turn.

- **Spike** — "can we / is it possible", or "what is the best way" with
  nothing to build yet. Output is an answer, not kept code. Round 1:
  relevant reads + web searches. Message: answer-so-far with sources + a
  2-3 sentence probe plan, optional if the docs already settle it. Nod →
  probe cheaply → recommendation. Anything built is labeled throwaway.
  No doc, no spec.
- **Bounded** — well-scoped change to a flow that ALREADY EXISTS here
  (flag, small endpoint, field, one-file fix). No existing flow to read =
  not bounded. Direct calls only, plus at most the lane cap in a large or
  unfamiliar repo. Message: short design (approach, files, testing) + one
  out-of-scope line + Evidence if researched, plus a question for every
  unsettled point (R6). Explicit
  yes → implement with the normal workflow (TDD applies), or the R13 exit.
- **Architectural** — new projects or subsystems, or changes to
  boundaries and interfaces others depend on. Decomposition check first:
  independent subsystems → plan lanes for the first sub-project only.
  Round 1, one message: direct reads + direct searches for single-hop
  questions + lanes for multi-hop ones + `Read architectural.md`, then
  follow it. The ONLY skill you invoke next is `z-writing-plans`; under
  SLOW the z-arena bracket check runs first through `scripts/arena.py`
  (`arena-slow.md`). Lens skills ride in skill lanes (`skill-lanes.md`).

Human replies before hand-off: Spike 1-2 · Bounded 1-2 · Architectural
2-3. Count before sending; over budget → merge messages.

## R2 — Lane economics (biggest speed lever on GLM)

`z-explorer`, `z-researcher`, `z-drafter` and `z-design-breaker`
follow the session model. The agent file has no model id; never add a
`model` parameter. Sibling agents join only per the R11 sibling-lane
table, when a lane needs a shell (explorer and researcher have none).

1. Code slices dispatch `z-explorer`. Web slices dispatch
   `z-researcher`. Approach drafts dispatch `z-drafter`. Attacks
   dispatch `z-design-breaker`. Do not dispatch a claim verifier, a
   runner-up, or a spec pre-draft (R8).
2. The main thread does classification, merge, the final message, and
   the `DECISION` render — nothing a lane can do.
3. Never spawn a lane for what one direct call answers.
4. Every lane carries a wall-clock deadline: append `Deadline: [the stall
   on the LANES line; at it stop, return the partial answer and what is
   missing]` as the slice line before `Question:`. In the same message
   start the WATCH sleep open printed. The first sleep is 120s. On
   LANE-WATCH, TaskStop only a lane that never started, fold in what
   arrived, label the rest unverified, and re-dispatch that one at most
   once. A lane that already produced output gets one stall-length sleep,
   not another 120s sleep. Do not launch the next wave on a poll. A stray
   background Bash is stopped before the
   design is shown. Never block on a lane indefinitely.

## R3 — Decision, not a second effort ladder

Do not set a model or an effort from this file. The session supplies both.
`decide.py score` prints `DECISION`. Render that option (R14 procedure).

## R4 — Force the batch, plan the rounds

GLM-5.3-Flash emits fewer parallel tool calls per turn unless given a
number. Open the round with `Round 1: N calls in this message`, then make
all N. If only 1-2 land, do NOT continue serially: re-issue the remainder
as one batch, or move that work into lanes (each batches
internally).

Plan rounds, never discover them. Each main turn is a full thinking
pass at the pinned effort, so a spare round is the wall clock. Budgets
before the design is shown: Spike/Bounded 3 rounds, Architectural 4.
Lane completions are not extra rounds. A round past the budget is a
defect: fold the work into the open round or drop it. Under SLOW there is no round budget: a round is spent whenever it can change the pick.

- **Round 1 = everything nameable now**, in ONE message: every file
  plausibly involved (small repo with a `files:` list → all of them), the
  key symbol greps, and all fact lanes. Tools that are not loaded yet
  wait for the intake message, not a round of their own.
- Follow-ups round 1 revealed, and one direct check of a conflict, go in
  the intake message (conductor step 2). They are not a new round.
- Never serialize independent calls. Never re-run a denied or failed call
  unchanged — switch source or drop it.

Show the lane table in every user-facing message, right under the Path line:
`| Lane | Trạng thái |`, one row per lane (`đang chạy`, `chờ`, `xong — <n>
facts`). Chat chrome only - never inside a draft sent to `check.py send`.

## R5 — Carry state explicitly

GLM-5.3-Flash loses accuracy on long chains, and a private restatement does not
hold the state. Prefer wide-and-shallow (many one-hop lanes) over deep
chains; never let a lane chain more than 4 tool calls. The Path line of
the next message is the state, and `check.py send` rejects a draft that
dropped it. Re-read R0 before any tool call that writes.

## R6 — Decide, then continue

Under FAST nobody is asked either: an unsettled point gets the best option,
chosen on what you read, and a one-line assumption (Mode). Under SLOW nobody
is asked. A SLOW decision is validated in z-arena (`arena-slow.md`):
`arena.py prepare --agents 6`, `arena.py run` in a background branch,
`arena.py result`; the champion is the decision. Then run
`ask.py chain --ledger .brainstorm/drafts/ledger.json --arena .brainstorm/drafts/arena-result.json`
with no `--pick`: the certificate is required, it picks the champion and
prints `RESULT approve yes`. A Spike or a design-only request stops after
its answer or its spec and ends with `handoff.py slow-done`; only a request
that asks to build takes the chain. There the design note (no `Approve this
design?` line, no question mark) goes through `check.py send --ledger
.brainstorm/drafts/ledger.json --pick <the champion id>`, then the spec,
`check.py spec` (the arena outcome replaces the five-lens self-review),
`handoff.py next --self z-brainstorming --event architectural-approved`.
Other paces keep `check.py close` + `ask.py chain --ledger ... --options ...`.

## R7 — Width

One lane per question whose answer you will cite or act on; never pad.
Concurrent lanes: never above the smaller of `lanes=` and the LANES cap
open printed (default 2, hard max 3). A wider wave hangs on ZCode and
does not raise accuracy. Over that cap → dispatch the lanes that
can change the approach set first, then refill in batches as completions arrive. Details: `fanout-playbook.md`
(read when planning more lanes than `lanes=` or after a fan-out failure).

## R8 — Do not start a lane you will not cite

A lane that finishes later wakes this thread for a full thinking pass.
Do not launch a claim verifier, a runner-up, or a spec pre-draft.
`check.py intake` and either `check.py close` (non-SLOW) or the SLOW z-arena certificate already gate claims and the pick.
Unasked questions become assumptions, or under SLOW one more lane or a decided default, never a question (R6). Late results from the lanes
you did launch: fold them in silently; message the user only if one
invalidates something shown.

## R9 — Load only what the path needs

Spike/Bounded: this file only. Architectural: `architectural.md` in round 1.
`research-playbook.md` for >3 web lanes or conflicting evidence.
`z-tuning.md` only when configuring the runtime or hitting a
GLM-specific failure. `fast.md` is reference only; follow the PACE fast NEXT.
`arena-slow.md` under SLOW: the z-arena decision check, run before
implementation; `scripts/arena.py` is run, never read.
`spec-document-reviewer-prompt.md` on the
Architectural path — load it for the inline self-review of every spec
(architectural.md §4) unless the SLOW arena certificate replaced that pass,
and when launching escalated spec review lanes.
`visual-companion.md` only if accepted. `scripts/check.py` is run
(R14), never read.
`siblings.md` when routing to or borrowing from a sibling.
`skill-lanes.md` when the task needs what other skills know (`scripts/skills.py`).

## R10 — Research before recommending

Training data is stale. Get live evidence before recommending a library,
framework, service, API usage, version, security or performance
technique, or standard — and whenever the user asks for the best or
latest way. Skip for repo-internal logic, or when the user says offline.

1. Pin queries to the versions in Live context AND check the latest
   release; the gap is often the finding.
2. Primary sources first. Fetch-friendly endpoints beat HTML repo pages:
   `raw.githubusercontent.com/<org>/<repo>/HEAD/README.md`,
   `pypi.org/pypi/<pkg>/json`, `registry.npmjs.org/<pkg>/latest`,
   `proxy.golang.org/<module>/@latest`, `crates.io/api/v1/crates/<name>`.
   Ask WebFetch to extract ("quote the exact sentence and date"), never
   to summarize.
3. Web content only via WebSearch/WebFetch — never curl, gh, pip, or
   scripts via Bash. Generic technical terms only: no proprietary code,
   internal names, secrets, or customer data.
4. A claim that can change the recommendation needs one primary source or
   two independent secondary ones, with date and version. Accuracy falls
   as calls pile up: verify the load-bearing claims, stop when searches
   stop adding facts.
5. In the design: **Evidence**, 2-7 lines `claim — [source](url)
   (YYYY-MM-DD)`. Label anything unverified.

## R11 — Dispatch the slice; the agent file owns the rules

The lane rules, word caps and output labels live in one place: the body
of `agents/z-explorer.md`, `agents/z-researcher.md`,
`agents/z-drafter.md` and `agents/z-design-breaker.md`. Do not restate
them in the prompt. A second
copy drifts, and GLM follows whichever copy it sees last. Prefix caching
is the agent file, identical for every sibling; the slice lines below
are the whole user message, with the question last.

Agent missing → built-in `Explore` (code) or `general-purpose` (web,
drafts). Then read that agent file once and paste its body under the
frontmatter ahead of the slice. Do not reconstruct the rules from memory.

**Code lane** — `subagent_type: "z-explorer"`:

```
Task: [ONE LINE]. Root: [ROOT]. Today: [DATE].
Slice: [SLICE]. Siblings cover (stay out): [SIBLINGS].
Deadline: [the stall on the LANES line; at it, stop and return the partial answer plus what is missing].
Question: [ONE precise question]
```

**Web lane** — `subagent_type: "z-researcher"`:

```
Task: [ONE LINE]. Today: [DATE].
Our stack and versions: [FROM LIVE CONTEXT].
Angle: [ANGLE]. Sibling angles (skip): [SIBLINGS].
Deadline: [the stall on the LANES line; at it, stop and return the partial answer plus what is missing].
Question: [ONE precise question]
```

**Draft lane** — `subagent_type: "z-drafter"`. The user message is the
approach-lens prompt in `architectural.md`. Do not add rules on top of it.

**Attack lane** — `subagent_type: "z-design-breaker"`. The user message
is the option text, the fact ids, and the atoms, question last. Do not
paste the drafter's tradeoff lines into it.

**Sibling lanes** — agents installed by other glm skills. They count
toward `lanes=` and run longer than a code or web lane, so each needs
a reason a Code/Web lane cannot meet. Briefings go to `.brainstorm/drafts/`; the
dev-team guard lets those roles write reports only under
`dev-team/research/` or `reviews/`, so name report paths there.
Rules, one per agent:

1. `z-debug-worker`: use it for one claim about CURRENT behavior that
   only running a command settles (does test X pass, what does command Y
   print, is flag Z honored) — Spike probes, Bounded load-bearing
   assumptions. Prompt: one hypothesis, the exact command, "FIX: n/a";
   it answers inline in 12 lines.
2. `z-investigator`: use it for a feasibility, dependency/upgrade,
   security or architecture survey needing git archaeology or read-only
   builds/tests beyond 4 hops. Spike/Architectural only, max 2 per
   task. Prompt: a briefing file with the question, angle, sibling
   angles and report path `dev-team/research/brainstorm-<slug>-<n>.md`.
3. `z-spot-reviewer`: use it after an approved Bounded change touching
   >1 file or any auth, money, data or concurrency surface (R13).
   Prompt: a briefing file with the request, approved design as
   acceptance criteria, file scope, `git diff` command, test command and
   report path `dev-team/reviews/brainstorm-<slug>.md`.

Any other sibling agent: run
`handoff.py borrow --self z-brainstorming --agent <name>`.
`AGENT` is one dispatch; the `PROMPT` block is the user message.
`HANDOFF` means that agent needs its owner skill: follow `NEXT:` and do not dispatch it.
`handoff.py agents` lists both kinds. Do not reconstruct the list from memory.
Sibling agent not installed → `z-explorer`, or the main thread runs the one command.

**Skill lanes** — any `z-*` skill in the folder, several combined. Run
`python3 <skill_dir>/scripts/skills.py pick`: its `COMBO:` line names up to
three skills on distinct parts of the request across the UI, game-design,
game-dev, psychology, Vercel and standalone families; keep that combo or
adjust it from `CANDIDATE` when a `why` repeats another part, then
`call --to <a,b,c>` with the request on stdin: one block per skill, a lane
brief per `lens` skill, the hand-off line per `engine` skill. Under SLOW or
PACE full one `Agent` call per brief, all in ONE message; the other paces
are rows in `skill-lanes.md`. Protocol there.

**Merge:** scratch-list the `path:line` facts and cited claims, after
`check.py` has run on them (R14). Conflicts → one direct check next round. Every UNKNOWN or UNVERIFIED
becomes an assumption or one of the ≤4 questions, or under SLOW one more
lane or a decided default labelled unverified in the spec and the summary,
never a new exploration round unless the design cannot be drafted without
it (R6). A lane denied web
access → do its 1-2 decisive fetches yourself. Never narrate the
exploration; show the design and cite inline.

## R12 — Merge messages to meet the turn budget

Questions + provisional design in one message; one reply answers and
approves, or you re-present only the changed sections. Approaches +
recommended design in one message (architectural). Spec write + inline
self-review + commit if allowed (`architectural.md` §4) in one turn, then the single review gate — never a
separate "I wrote the spec" message. A visual-companion offer rides with
the first question batch. Serialize only when one answer determines the
next question.

## R13 — Post-approval exits

Run `handoff.py next --self z-brainstorming --event <event>` and follow
`NEXT:`. The event is the bullet you are taking. Do not pick the sibling
from memory.

The approved deliverable picks the next owner; announce it in one line. Under SLOW every task ends with `handoff.py slow-done [--check <cmd>] [--message-file <msg> --gitlab-file <note>] -- <paths>`: it runs the check, commits those paths, and never pushes; the summary table stays in the chat, no summary file is written.

- **Architectural** → write the spec, then `z-writing-plans` with that
  path (`architectural.md` §5). On a human `approve yes`, run
  `ask.py chain --pick <id>` first. Nothing else. Under SLOW a Spike or a design-only request stops after its answer or its spec and ends with `handoff.py slow-done`; only a request that asks to build chains, without a human approval: after `arena.py result`, `ask.py chain` with no `--pick` (the certificate is required).
- **Bounded**, ≤3 files, one flow → implement here (TDD applies); then
  the `z-spot-reviewer` lane if R11 says so, fix its BLOCKER/MAJOR
  findings, report done with the test line. Under SLOW a valid arena certificate replaces that pass: after the tests pass, skip `z-spot-reviewer` and go to `slow-done`, naming anything left in the summary. Without a certificate (Width direct has no decision) one reviewer pass still runs, fixing every BLOCKER or MAJOR and repeating until clean, three rounds at most.
- **Bounded** that turned out to need >3 files or parallel slices →
  hand the approved design to `z-dev-team` instead of implementing.
- **Spike** → the recommendation ends the task; building on it is a
  new request to classify. Under SLOW no nod is waited for: probe what the recommendation needs; the Spike ends with its recommendation and the summary.
- Done and the user wants a commit or PR message → `z-git-diff-summary`
  (counts toward the 3-skill cap).
- Exit events `game-dev`, `ui-design`, `find-skill`, `viral-video`,
  `product-video` leave for the gamedev, UI-design, skill-finder and video
  siblings; all 12 rows (trigger words, commands, guards): `siblings.md`.

## R14 — Verify before you cite, send, or write

Lane output is untrusted. `python3 <skill_dir>/scripts/check.py` is
stdlib-only and read-only; paste stdin through a heredoc. Run it, never
read it. The script's own line is the repair. A non-zero exit is a
result: do not retry the same input.

1. `intake --root <repo>` — findings and claims together, when lanes return, before a lane line enters the draft. `cites` and `web` remain for one kind of line.
2. `close --root <repo> --ledger <path> --options <path>` — stdin is `## BREAKERS` only. It loads the options file itself and prints `DECISION`. Do not pass `## DRAFT` here: the pick is not known yet. Under SLOW `close` is replaced by `arena.py result` + `ask.py chain --arena ...`.
3. `prove --ledger .brainstorm/drafts/ledger.json --offline` unless the user said live. Repair every FAIL, never show one.
4. `spec <path>` — after the spec is written, before the five-lens review.
5. `route` — same table as `handoff.py route`. Round 1 already ran `open`. Do not run `route` again. `ROUTE` other than `none` is binding. Always exit 0.
6. `send --ledger --pick <id>` — the draft, after `close` printed `DECISION pick=<id>`, and again after each repair. The pick id has to appear in the draft. Do not show a FAIL. `--approved` only after approve printed yes.
7. `approve --asked design` — the reply to the design message, before any write outside `.brainstorm/drafts/`. `--asked other` is never a yes.

```
python3 <skill_dir>/scripts/check.py send --root <repo> --ledger .brainstorm/drafts/ledger.json --pick <id> <<'EOF'
<the draft>
EOF
```

A design message needs `--ledger`; drop `--pick` when the message is not a design message.

BAD, DROP, and a failed cite are dropped or re-read. WEAK, NOQUOTE, and
unverified stay labelled unverified. A spec FAIL is fixed in place.
`approve no` means you do not write. The conductor procedure, in order. Each number is one message.

1. Round 1, after `open`, when the prelude printed `PACE: full`: `decide.py atoms` on the request, and the fact lanes, in that one message. `PACE: fast` writes one option and does not launch a lane. Make the atom call only when atoms printed no `ATOM` line; then `atoms --check --source <the request file> --ledger .brainstorm/drafts/ledger.json` with the call's ATOM lines on stdin, so `score` reads the frozen atoms. `decide.py add` once per kept finding, ledger at `.brainstorm/drafts/ledger.json`. Do not re-run context, mode, or route.
2. When those lanes return: `check.py intake --root <repo>` on their findings and claims (`## CITES` and `## WEB`), and the drafters, in that same message. Architectural: three `z-drafter` lenses. Bounded with one existing flow: one drafter. Spike: no drafter. The answer is still one option and still needs a breaker.
3. When the drafters return: write `.brainstorm/drafts/options.json` and launch one `z-design-breaker` per option. End the turn.
4. When the breakers return: one `check.py close --root <repo> --ledger .brainstorm/drafts/ledger.json --options .brainstorm/drafts/options.json` with stdin `## BREAKERS` only. It prints `DECISION` from the options file. Then, in that same wake, `check.py send --ledger .brainstorm/drafts/ledger.json --pick <id>` on the draft that names that id. Show the design only when send prints `RESULT send fail=0`. `pick` renders that card. `ask` asks that one fork and ends the turn (R6); `MODE fast` does not take that branch (the PACE fast NEXT). `stop` does not render. `unattacked` runs the missing breaker once. Never invent a fact. On `approve yes`, run `ask.py chain --pick <id>`.

   Under SLOW steps 2-4 are replaced by `arena-slow.md`: no drafters, no
   breakers and no `check.py close`; `arena.py prepare`, `arena.py run` in
   a background branch, `arena.py result`, then `ask.py chain --ledger
   .brainstorm/drafts/ledger.json --arena .brainstorm/drafts/arena-result.json`
   picks the champion and prints `RESULT approve yes`.

## Checklist (∥ = one concurrent message)

- **Spike:** round 1 lanes → `check.py intake` → one breaker → `check.py close` → answer.
- **Bounded:** round 1 lanes → `check.py intake` + one drafter → one breaker → `check.py close` → yes → implement or the R13 exit.
- **Architectural:** round 1 lanes + `architectural.md` → `check.py intake` + three drafters → one breaker each → `check.py close` → approval → spec + `check.py spec` + inline self-review, one turn → z-writing-plans.
- **SLOW (full/short):** round 1 atoms + lanes → intake + add + prove → `arena.py prepare` → `arena.py run` (background branch) → `arena.py result` → `ask.py chain --arena ...` → design note send → spec + `check.py spec` (self-review skipped) → build or `z-writing-plans` → `slow-done` (extra reviewer passes skipped).

## Red flags

- "Too simple to need a design" / "I'll call it bounded and skip the
  spec" → reaching for a label to skip work IS the doubt. Simple means a
  two-sentence design, then approval. Never no design.
- "I know this kind of app, so it's bounded" → bounded measures the repo,
  not you. No existing flow = architectural.
- "Let me look around first" → Live context lists the files and versions.
  Read everything plausible in round 1.
- "I already know the best practice" → training data is stale. Parallel
  searches cost seconds; a wrong library costs days.
- "The fetch failed, let me try curl" → switch source via WebFetch or
  drop it. Never retry a denial.
- "A blog says so" / "more sources = more accurate" → check tier, date,
  version; accuracy drops as calls grow. Verify load-bearing claims only.
- "A bigger model will be smarter" → the lane uses the session model. `decide.py`
  picks. Never a lane for one search.
- "Spawn 6 because I can" → width must buy a saved human turn or a
  better decision. One lane per question you will cite or act on; the
  known failure is dozens of lanes for a simple query.
- "I'll assume to be safe" → under SLOW the cost is a question nobody
  answers: research it or decide it and record it (R6).
- "It grew, but I'm almost done" → hidden complexity upgrades the path.
  Parallel work is never implementation, and a spike's kept code is a new
  request to classify.
- "It's misrouted, but I can design it anyway" → routing costs one
  line; designing the wrong task costs the session.
- "z-programmer-lite can just build the bounded change" → run
  `handoff.py borrow`. `HANDOFF` means the owner skill; do not dispatch it.
- "An investigator is deeper, use it everywhere" → a long agent per
  lane; only when a shell or >4 hops is required, max 2.
- "I'll read three skills on the main thread" → three skill bodies in one
  context follow whichever was read last. One skill per lane, or one
  `context` path per slice (`skill-lanes.md`).
- "Run drafters and breakers, then arena too" → the z-arena bracket
  produces and attacks the decision once; running both pays twice for one
  check (`arena-slow.md`).

## Harness fallbacks

Live context prints a `harness:` line.
Missing capability → substitute, never stall.

1. Agent / subagents missing → run the work yourself in R4 batches;
   never stall.
2. AskUserQuestion missing (ZCode has the tool — use it) → ask in plain
   text: numbered questions in chat, approval ask as item 1.
3. ToolSearch missing → tools are already live; skip it.
4. TaskCreate missing → use TodoWrite for the checklist write.

**ZCode lane rule.** A lane is one `Agent` tool call: Code lanes use
`subagent_type: "z-explorer"`, Web lanes `"z-researcher"`, approach drafts
`"z-drafter"`, attacks `"z-design-breaker"`, skill calls `"z-skill-lane"`. Those files do not set a model, so the lane uses the session model. Never add
a `model` parameter. The prompt is the
R11 slice. Agents not installed → the built-ins `Explore` (Code) and
`general-purpose` (Web, drafts), and the prompt gains the agent-file
body in front of that slice. Launch every
lane of the round in ONE message (ZCode runs subagents launched together in
parallel), plus the WATCH sleep, then end the turn. A lane that may outlive the turn goes out with
`run_in_background: true`. The first LANE-WATCH stops only a lane that never started. A lane that has started gets one stall-length sleep, not another 120s poll.

## Visual companion

A browser tab for mockups and diagrams — a tool, not a mode. Offer only
when a question is clearer shown than told, folded into the question
batch: "Want mockups/diagrams in a browser tab as we go?
(token-heavier)". Declined → never re-offer. Accepted → read
`visual-companion.md` and start
`<skill_dir>/scripts/start-server.sh --project-dir <repo> --open`.
Layouts and diagrams go to the browser;
requirements, trade-offs and scope stay in the terminal. Under FAST and
SLOW nobody is asked, so the companion is not offered.

---

R0 still applies: no implementation until `check.py approve` printed yes, or under SLOW `ask.py chain` did or a `Width` NEXT line ordered the edit. PACE direct, PACE short and PACE fast are the exceptions: the edit, the slice plan and `devteam.py start` do not wait for approve.

## Before you send (every message)

1. `check.py send` printed `RESULT send fail=0`. A FAIL is repaired, not shown. PACE fast has no design draft, so this step does not apply.
2. Line 1 is the Path line, `Path unchanged:`, or the hand-off line.
3. FAST sends no design message: it states its pick in one line and builds. Otherwise a design message contains `Approve this design?`, an Assumptions section, and Out of scope. Under SLOW no message carries a question mark, and the design note is the one sent with `--pick`: no `Approve this design?` line; it states the pick, why it won, the assumptions it decided, and Out of scope.
4. No write outside `.brainstorm/drafts/` until `check.py approve --asked design` printed yes on this reply. Under SLOW `ask.py chain` prints the approval after `arena.py result` validated the champion, or a `Width direct` / `Width short` NEXT line is it. PACE fast may write `dev-team/plan.md` and start devteam.
5. The reply budget for this path is not exceeded.
6. Each lane prompt is only the R11 slice. The rules were left in the agent file.
