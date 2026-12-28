# 10.24 (from 10.23) — 2026-12-28: SLOW ends without filing a summary

`handoff.py slow-done` no longer takes `--summary-file` and never writes
`.done-slow/`: the summary table stays in the chat. It keeps the SLOW commit
contract — the check and the named paths commit like `fast-done`, a named
folder still covers the dirty files under it, and a read-only run with no
paths commits nothing (no check, no notes). The `MODE slow` pointer, the R13
exits and the arena-slow flows say the same.

# 10.23 (from 10.22) — 2026-12-19: SLOW validates the decision in z-arena and trims later QC

Under SLOW the decision now passes a small z-arena bracket before any
implementation, and the later QC passes that repeated the same check are cut.

- `scripts/arena.py` is the SLOW stage entry point. `prepare` builds
  `.brainstorm/drafts/arena-task.md` from the saved request, frozen atoms,
  ledger facts and live context, and initializes a fresh small arena (default
  6 opponents, 2-7 allowed: under 8). `run` drives it through z-arena's
  headless parallel runner in a background branch (or the Agent lane when no
  API key is present). `result` verifies the champion covers every frozen
  MUST requirement and writes `.brainstorm/drafts/arena-result.json` with the
  solution path and sha256.
- `ask.py chain` without `--pick` now requires a valid z-arena certificate,
  picks the champion id, writes `chain.json` with `mode: slow` and
  `arena: true`, and prints `RESULT approve yes`. Missing, stale or tampered
  certificates are refused with the one repair; a human `--pick` is unchanged.
- SLOW full and Width short replace the three-drafter / breaker waves,
  `check.py close`/`decide.py score`, the spec five-lens self-review and the
  extra post-build reviewer passes with the arena check. `check.py spec`,
  `check.py send`, tests, the Width short mutant gate and `slow-done --check`
  stay. z-dev-team skips its extra post-finish z-code-reviewer pass when the
  chain carries `arena: true`; the engine's own review stays.
- z-arena gains `scripts/arena_run.py`: the same bracket state machine,
  prompts, rubric and templates, but each phase fans out through `zai_client`
  with at most 8 concurrent HTTP calls; every competitor receives the same
  task and one strategy card, waves use `--wave agents`. `zai_client.py` and
  `flash_pin.py` are vendored into z-arena by `_shared/sync.sh`.
- The SLOW prelude saves `.brainstorm/drafts/request.txt` and `context.txt`
  for `arena.py prepare` and prints the new flow. `arena-slow.md` documents
  the protocol, the Agent fallback and the exact list of skipped QC steps.

z-dev-team: SKILL.md Phase 4 gains the `arena: true` exception; z-arena gets
its metadata models/harness lines; `_shared/handoff.py` propagates the SLOW
contract and prelude to every ring skill.

# 10.22 (from 10.21) — 2026-12-19: purpose namespaces and combo picks

Every skill in the folder now carries a purpose namespace in its folder and
frontmatter name: `z-ui-*` for visual styles, design systems, UI research,
motion and GSAP; `z-game-design-*` and `z-game-dev-*`; `z-psychology-*`;
`z-vercel-*`; `z-lang-*`; plus the core workflow names that already state
their purpose. The 66 skills that had no `z-` prefix in the folder are
included, so `scripts/skills.py` catalogs all 191 siblings beside itself.

- `scripts/skills.py pick` prints a `COMBO:` line: up to three skills whose
  matched request tokens cover different parts of the request. The first
  candidate leads; each next one is chosen by the marginal weight of its
  still-uncovered tokens, so a specialist on a rare token beats a
  generalist whose only new match is a generic word (`page`, `menu`,
  `style`, ...). A user-only skill joins only when the request names it.
- `skill-lanes.md` documents the purpose families, the combo line, and how
  to adjust a combo from `CANDIDATE`; `siblings.md` states that all other
  families are lenses called through skill lanes.
- Tests cover the combo line, generic-token filtering, user-only skipping,
  that every top-level z-* skill in the real folder is cataloged, and a
  multi-domain request combining skills across families.

# 10.21 (from 10.20) — 2026-12-19: every skill in the folder is callable

The 31 UI, motion and GSAP skills that sat beside z-brainstorming without
the prefix were invisible to `scripts/skills.py`, which catalogs only `z-*`
folders. All 31 are renamed to `z-<name>` (frontmatter `name` and
cross-skill references follow), so the catalog now covers every skill in
the folder beside the 13 hand-off engines.

- `scripts/skills.py call --to` resolves a short name, `/z-name` or
  `$z-name` to the catalog name, deduplicates after resolving, and suggests
  prefixed near names for a mistyped short name.
- A lens block now cites `<skill>/<file>:<line>` (SKILL.md or a reference
  file the skill names), matching `check.py cites` and the new skills whose
  rules live in `RECIPES.md`/`STANDARDS.md`; `agents/z-skill-lane.md`
  carries the same wording.
- `skill-lanes.md` gains Combine: run `pick` once, keep 1-3 candidates that
  answer distinct questions, call them in one `call --to`; lists the UI and
  motion families and a worked combination example.
- SKILL.md R1 and R11 run `skills.py pick` before `call --to`; the
  description and `when_to_use` say any z-* skill in the folder can be
  called and combined. `pick`'s NEXT line asks for up to three candidates
  on different parts of the request.
- New tests cover short, slash, dollar and duplicate name resolution in
  `_shared/tests/test_brainstorm_skills.py`.

`_shared/handoff.py` and z-dev-team: unchanged.

# 10.20 (from 10.19) — 2026-12-17: any z-* skill, several at once

z-brainstorming reached 13 sibling skills, one at a time, through a
sequential hand-off capped at three. A task that needed what several other
skills know (a style, a component set, an accessibility checklist) loaded
them one by one on the main thread, where three skill bodies fight over one
context, or went without.

- `scripts/skills.py pick` ranks every `z-*` skill installed next to
  z-brainstorming against the request: IDF-weighted token overlap over the
  skill's own name, `when_to_use` and `description`, Vietnamese diacritics
  folded, function words dropped on the request side, a compound name reached
  from its split parts (`neo brutalism`), a `$z-<name>` mention first.
  `call --to a,b,c` validates the names (a mistyped one gets `NEAR:` by
  token, then by prefix), prints one block per skill, at most the lane cap
  per wave, and a NEXT line for the pace it was given; with no request on
  stdin it says the pace is unknown instead of guessing. The hand-off line
  quotes its `--why` value, so it copies as one argument.
- Two kinds. A `lens` skill (rules to apply) runs in a `z-skill-lane`: a
  read-only agent that reads that one `SKILL.md` and returns cited rules;
  one Agent call per skill, all in ONE message. An `engine` skill (one of
  the 13 in `handoff.SKILLS`) never runs in a lane: `call` prints the
  `handoff.py call` line, and the 3-skill chain cap stands.
- A skill with `disable-model-invocation: true` prints `invoke=user` and
  runs only when the request itself names it.
- Under PACE fast the same blocks are `context` paths of the plan slice;
  under PACE direct or short they are one batch of Reads.
- A lane brief goes through `check.py cites --root <skills root>` before a
  rule enters a draft. The agent keeps one rule per line: two cites on one
  line come back `NOQUOTE`, unchecked.
- SKILL.md: the description and `when_to_use` name the new path, and R1,
  R9, R11, the ZCode lane rule and Red flags point at `skill-lanes.md`,
  which holds the protocol. The guard "subagents never invoke skills" is
  now "subagents never run `handoff.py`; a skill lane reads only the one
  skill its prompt names".

`_shared/handoff.py` and z-dev-team: unchanged.

# 10.19 (from 10.18) — 2026-12-11: done means the real check passed, in every mode

FAST could end a coding task on a sentence. `fast-done` checked the two note
files and committed, so "After those tests pass" was only a promise, and a
run could close on "not verified". SLOW already had the machine gate. Both
modes share it now.

- `fast-done --check <cmd>` runs the check before it stages anything and
  commits nothing when the check is missing, fails or cannot run (`FAIL
  check`). A path that is clean or already committed needs no check.
- Every FAST NEXT line ends with `fast-done --check <the command that proves
  the change works for real: the test command, and the app, CLI or page when
  the change has one>` and one sentence: written code is not done until that
  check passed in this session; one that fails or cannot run means NOT DONE.
- SLOW prints the same check text and the same sentence in its `slow-done`
  ending. Nothing else in its output changes.
- The check is the command that proves the change works (the tests, and the
  real entry point when there is one), not a green full suite: a failure
  outside the change is reported separately.

z-dev-team: unchanged. Its `finish` still prints the `fast-done` command; a
path still dirty there gets the gate repair line.

# 10.18 (from 10.17) — 2026-12-11: FAST decides and never waits for a design approval

FAST is the default, but it stopped for a design approval whenever a request
read as design-shaped or larger than its pace. Two session logs show the
same move: the skill labels the request `PACE short`, the model calls that a
misroute, and it takes the body's lane chain through to "Approve this
design?" and a list of decisions to settle. "Do not ask" named no owner for
an open design choice, so the body's classify-ask-approve flow claimed it,
and three copies disagreed with the NEXT line.

- Every FAST brainstorming NEXT line (direct, short and fast) now ends with
  one sentence. FAST decides, nobody is asked. A wish is a request to build.
  An open design choice is the model's, weighed on what it read, with the
  pick and its assumptions stated in one line each. A money, auth or legal
  risk takes the safest option that still delivers. On the default branch a
  working branch is cut first, because fast-done commits where the checkout
  is.
- A request that outgrows PACE direct or PACE short, or arrives as a wish, is
  told in that same NEXT line to take the PACE fast route in the same turn
  instead of stopping.
- The FAST prelude prints `PACE: fast`. It printed `PACE: full`, the label
  R14 step 1 keys the atom-and-lane chain on.
- The three `gate:` lines of context.sh no longer ask a FAST run for a design
  draft or an approval line: a PACE direct, short or fast NEXT line is itself
  the approval.
- SKILL.md says the same at each point a run used to stop: the Mode section,
  hard rule 1, R0, R1, R6, the final R0 line and the before-you-send list.
  The lane-and-approval sections are background under FAST, never a gate.

z-dev-team: a BLOCKED lane and a plan that fails its lint three times are
answered by the Conductor under FAST as under SLOW. SLOW is unchanged.

# 10.17 (from 10.16) — 2026-12-03: SLOW is a directive bound to its session

A session turns SLOW only when the user asks for it: the mode phrase alone
in its sentence (`SLOW mode.`), an imperative lead-in (`Dung SLOW mode cho
phan refactor`, `use FAST`), or a correction right before it (`but actually
FAST`). A question, a complaint or a rule statement that merely mentions
SLOW keeps FAST. The mode stamp carries the session id and the time: a
SLOW stamp holds for six hours, only in the session that wrote it, and
never crosses into another session. A dropped stamp is said out loud
(`NOTE: a SLOW stamp from another session was not carried over; say SLOW
mode to resume SLOW`) instead of switching modes silently. The FAST chain
stamp carries the session id too and lives one day. `ask.py mode` prints
the same NOTE.

# 10.16 (from 10.15) — 2026-11-27: SLOW is fully automatic

Under SLOW nobody is asked: SLOW is fully automatic. The engine's pick is
the approval, so `ask.py chain` without `--pick` chains the engine's
leader and prints `RESULT approve yes`. `check.py send` fails any question
mark under SLOW, the `Approve this design?` line included; the design note
sent with `--pick` still needs an Out of scope line and an assumptions
line. Every SLOW task ends with `handoff.py slow-done`, which
files the summary table under `.done-slow` and commits those paths with
it, never pushing. R6 is now "Decide, then continue": an unsettled point
gets one more lane or a decided default (hard rule 6, R8, R11), there is
no round budget under SLOW (R4), and a Bounded change built here always
gets one z-spot-reviewer pass (R13). No pace starts `ask.py wait` or
`ask.py cancel` any more; their code stays for a caller that has a reply
to wait for. A Spike or a design-only request stops after its answer or
its spec; only a request that asks to build chains. Hard rule 1 scopes the
SLOW approval: `ask.py chain` where the NEXT line starts the chain, and the
`Width direct` or `Width short` NEXT line itself where it orders the edit.
The playbooks send an open point to a lane instead of the user. `decide.py
atoms --check --ledger` now stores the frozen atoms: nothing stored them, so
`score` credited every option with covering every atom. FAST is unchanged.

# 10.15 (from 10.14) — 2026-11-26: the SLOW wait has a limit

Superseded the same day by 10.16: its code half stands (`ask.py wait`
stops at `--timeout`), its R6 half does not; no pace starts the wait now.

Under SLOW `ask.py wait` now stops at `--timeout` (900 seconds) like
FAST, and picks nothing when it does: it prints TIMEOUT, writes no chain
and does not read the ledger or the options. Its NEXT line says nothing
is approved and the reply comes in chat. The sentence every SLOW NEXT
line ends with drops "no timer", and R6 names TIMEOUT. FAST is unchanged.

# 10.14 (from 10.13) — 2026-11-26: SLOW asks and waits

Under SLOW nothing is assumed: every SLOW `NEXT` line the prelude prints
ends with one sentence that sends each unsettled point to the user and ends
the turn until the reply, with no cap of four. `ask.py wait` has no deadline
under SLOW and never picks; `check.py approve` refuses an AUTO block and
`check.py send` has no four-question cap under a slow stamp. R6 is retitled
"Ask, then wait", and R8, R11, the red flag and R13 no longer turn a question
into an assumption. Two tests that read the real repository's mode stamp now
state their own stamp. `ask.py chain` records a SLOW run as mode slow; it used to
write fast. FAST is unchanged.

# 10.13 (from 10.12) — 2026-11-25: audit fixes

Read-only audit of this folder. The FAST spec text now names the eight
headings `check.py spec` requires (the binding NEXT line lives in
`handoff.py`). Remaining "Flash lane" wording became lane wording, the
companion files point at existing settings and commands again, the
`check.py` mode list is complete, `context.sh` says `open` already
routed, and five files over 100 lines gained a contents list. An independent
review then corrected what that audit got wrong: `bind` checks a draft and
saves nothing while `close` and `prove` write files, no agent file holds the
model or the effort, the effort row says what is not documented, and the
contents lines quote the real section names.

# 10.12 (from 10.11) — 2026-11-25: six session models in the wording

The model layer names six session models: GLM 5.4 (id glm-5.4, pro tier)
joins the five of the previous sweep. The tuning table and the metadata
models line list six ids. The tuning doc no longer says model and effort
live in the agent frontmatter: the session supplies the model and each
agent file carries only a thoughtLevel line. It counts eleven installed
skills. The drafter and design-breaker agents no longer call themselves
flash lanes. The visual companion lets a GLM 5.4 lane read a screenshot
(vendor model page, 2026-11-25). No lane is promoted.

# 10.11 (from 10.10) — 2026-11-19: five session models in the wording

The 2026-11-19 model layer names five session models. The description drops
its flash-only tuning claim and now addresses any session model — flash,
pro, or Claude-tier — inside the 1024-char ceiling. The companions stop
assuming a flash session: visual-companion, fanout-playbook and
research-playbook speak of the session model. Lane model ids and
thoughtLevel stay.

# 10.10 (from 10.9) — FAST picks inside the opening call

Model ids and thoughtLevel stay. `handoff.py open` now runs `ask.py fast`
itself when the mode is fast and the pace is full: the single option is the
request, and the pick, its `RESULT approve yes`, and `chain.json` all print
from one call, so the model spends its next turn on the draft instead of an
options write, a fast call, and an approve call. `fast.md` is reference
only; the PACE fast NEXT carries the flow. `check.py spec` prints the
`HANDOFF z-writing-plans` block itself on fail=0 under the fast chain, so
the separate `handoff.py next` call is gone from that step. Every gate
(send, spec, cites) still runs.

# 10.8 (from 10.7) — short work skips the lane chain

Model ids and thoughtLevel stay. A one-file request was still offered FAST,
then a spec, a plan, and a full z-dev-team run. `handoff.py open` now prints
`PACE: direct` or `PACE: short` and a `NEXT` line that implements the change
in this session. A question mark stays on the full path. FAST, the plan, and
the dev-team chain stay for heavy work (auth, payment, a new system, a rewrite).
A general documentation request stays on the doc catalog. One quick dev-team
slice is one code slice of at most two files; a second slice keeps review.

# 10.9 (from 10.8) — FAST skips the design lanes

`MODE fast` no longer opens explorer, researcher, drafter, or breaker lanes,
and it does not read `architectural.md`. One option is the request. The plan
is one inline write plus `check`, not `build`. z-dev-team runs each
non-high-risk code slice as one lane. `commit-red` still freezes tests.
A high-risk slice keeps RED, GREEN, and review. Model ids and thoughtLevel
stay.

# 10.7 (from 10.6) — one opening call

Model ids and thoughtLevel stay. The first model turn was route, then
context, then mode, because GLM emits about one tool call per thinking
pass. `handoff.py open` runs those three in one process and prints one
`NEXT`. Atoms and the fact lanes stay the next message, so they still
run together. `decide.py` still closes the pick. The call finds `handoff.py` from the
skill's base directory, refuses an empty stdin, and a failed prelude
does not print a success `NEXT`. Dev-team's first engine call is still
`start`, not `next`.

# 10.6 (from 10.5) — the seven skills call each other

`handoff.py call --to` hands the next step to any of the seven skills when
this skill does not own that step. `handoff.py borrow --agent` prints an
`AGENT` dispatch for a sibling agent whose prompt is self-contained, and a
`HANDOFF` for an agent that needs its owner's engine (programmers, leader,
plan writers, audit batches). The chain cap of 3 still applies. Subagents
still do not load skills.

# 10.5 (from 10.4) — FAST mode

Startup runs `ask.py mode` before any lane. The request names FAST, or the
user picks it at the one question `Dùng chế độ FAST không?`. FAST reads
`fast.md`: the script picks the scored option, including a narrow margin,
an unattacked leader, or an all-broken set, writes the spec, and hands off
with `chain.json` `"mode": "fast"`. z-writing-plans and z-dev-team then
run without another design question. The 15-minute silence path is unchanged
and still refuses an unattacked or all-broken set. Model ids and
thoughtLevel are unchanged.

# 10.4 (from 10.3) — fewer thinking passes

Model ids and thoughtLevel stay. Wall clock was the number of main
turns and the lanes that woke the main thread when they finished.

- `check.py intake` runs cites and web in one call. `check.py close`
  runs break and score. It reads the options file, so the pick is not
  `DECISION stop` from an empty stdin. `send` follows in the same wake,
  once the pick id is known.
- The conductor is four messages on the architectural path and three on
  spike and bounded. A claim verifier, a runner-up, and a spec
  pre-draft are not dispatched.
- Lane ceilings: explorer 5, researcher 6, drafter 4, breaker 4. The
  cap leaves one turn for the report after the tool calls the agent
  file allows. It is a stuck-run ceiling, not a budget.

# 10.3 (from 10.2) — Flash proposes, the engine closes

The session model is GLM-5.3-Flash. `decide.py score` prints `DECISION`;
the main thread renders it and does not pick an approach. Explorer and
researcher are `high`; drafter and `z-design-breaker` are `max`.
Nothing promotes a lane to GLM-5.3. Model and effort live only in the
agent frontmatter.

# 10.2 (from 10.1) — one router for every sibling

`scripts/handoff.py` (vendored from `_shared/handoff.py`) is the binding
misroute and exit check. Round 1 runs `route --self z-brainstorming`.
`HANDOFF` means read that sibling's SKILL.md and stop. `next --event` is
how an approved design leaves. The chain stops at 3 skills. `check.py route`
uses the same table.

# 10.1 (from 10.0) — gates the model was dropping, checked by script

GLM-5.3 drops rules that sit in the middle of a long prompt, treats a
private restatement as optional, and fabricates lines to satisfy a minimum
count. The checks that used to be prose now fail closed in `check.py`:

- `route` catches an obvious misroute (bug, viability, commit message,
  approved plan) and is binding when it names a skill.
- `send` rejects a draft whose first line is not the Path line, a design
  that omits assumptions or out of scope, an Architectural draft with
  fewer than two `APPROACH N:` lines, a citation that does not match the
  file, an undated URL, or a code fence over 40 lines.
- `approve --asked design` returns yes only for an approval token at the
  start of the reply. "sounds good", "ok", and a reply to a side question
  return no.
- Lane templates no longer demand 3-6 findings or 2-6 claims. Zero is valid.
- `z-explorer`, `z-researcher` and new `z-drafter` pin Flash at
  `thoughtLevel: max`. Approach drafts, the claim verifier and the runner-up
  use `z-drafter` instead of the session model. `context.sh` prints the
  three gates at the top of the block the model just received.
- Lane rules have one home, the agent file. The dispatch prompt is only
  the slice (task, root, date, angle, question). A missing agent is the
  one case that pastes the agent body in front of that slice.
- R14 no longer restates the checker. `check.py` prints the repair, and
  the skill only says when to run each mode, so the body stays under the
  500-line point where GLM starts dropping rules in the middle.

# 10.0 (from 9.9) — mechanical verification, hard-rule header, tables to rules

New `scripts/check.py` (stdlib-only, read-only) and R14, "Verify before you
cite". Three modes read lane output on stdin through a heredoc: `cites`
checks each `path:line — fact — "snippet"` against the repo, `web` lints
`claim — tier — URL — date — "quote"` lines (OK, WEAK, DROP), `spec` lints
the written spec. The main thread runs the first two in round 2 and the third
in the spec turn; BAD and DROP items are never cited, WEAK and unchecked items
are labelled unverified. SKILL.md opens with eight numbered hard rules (the
approval gate, the Path line, round-1 batch, no unseen citations, check.py,
at most 4 questions, judgment vs lanes, no downgrade) and closes with a
six-line "Before you send" checklist. The R1 hand-off table, the R11 sibling
lane table and the harness fallback table became numbered rules, since GLM
mishandles delegation tables. The Code lane gains rules for copied paths and
line numbers, a verbatim snippet on every FINDINGS line and a "write the
report now" turn limit (cap 150 words); the Web lane gains copied-URL and
quote-only-from-fetch rules (the explorer and researcher agent files carry
the same text, and `maxTurns` rises to 6 and 7). Three new red flags. The
architectural spec turn lints the spec before self-review and Evidence lines
come from `check.py web`. z-tuning.md gains four failure rows and section 7.

# 9.9 (from 9.8) — orchestrate every sibling skill and agent

R1 triage now covers all seven sibling skills: `z-requirements-code-audit`
(code vs spec), `z-doc-generator` (document existing code) and
`z-git-diff-summary` (branch summary, commit/PR message) join the table, and
`z-dev-team` also takes settled tasks the user asks to just implement,
review, refactor or migrate. Mixed requests hand off the first step only; a
missing sibling is reported with the install command. R11 adds a sibling-lane
table: `z-debug-worker` for a claim about current behavior that only a
command settles, `z-investigator` (max 2, Spike/Architectural) for surveys
needing a shell or more than 4 hops, `z-spot-reviewer` after an approved
Bounded change touching more than one file or a sensitive surface. Briefings
go to `.brainstorm/drafts/`, reports to the paths the dev-team guard allows.
Every other sibling agent is reached only through its owner skill. New R13
fixes the post-approval exits (Architectural to z-writing-plans, small
Bounded implemented here plus spot review, larger Bounded to z-dev-team,
optional z-git-diff-summary at the end). Two
new red flags.

# 9.8 (from 9.7) — sibling triage: route misrouted tasks instead of designing them

R1 gains a triage step before the Path line: a request that is actually a raw
product idea or viability question (`z-idea-to-spec`), a bug, failing test or
unexpected behavior (`z-systematic-debugging`), an already-approved design
(`z-writing-plans`) or an already-approved plan (`z-dev-team`) is announced
in one line and handed off via the Skill tool with a 2-3 line summary, instead
of being brainstormed. Guards: routing is not implementation (R0 unchanged), at
most 3 skills per task counting this one, one hand-off direction per task (the
target skill owns it and never routes back), lanes and subagents never invoke
skills, and mid-task the only hand-off point is a path upgrade that reveals the
task belongs to a sibling. New red flag: "It's misrouted, but I can design it
anyway."

# 9.7 (from 9.6) — protocol alignment: out-of-scope + costly ambiguity

Design output now always names what it will NOT do: the Bounded message carries a
one-line out-of-scope, the architectural design message gains an "Out of scope"
section (§2 item 8), and the spec carries it forward alongside Evidence and
Assumptions (§4). R6 names the costly-ambiguity case explicitly: a decision the
whole design rests on with no ≥80% answer in sight is a forking question — ask
it, never pick silently. Maps the skill onto the user's GLM coding protocol
(clarify phase: restate, assumptions, out-of-scope, ask when two readings are
both plausible and the wrong one is expensive).

# 9.6 (from 9.5) — context.sh git block concurrency

context.sh: `git ls-files` output is captured once and reused for the tracked
count, the `files:` line and the `tree:` aggregation (it ran two to three times
before); the hot-dir `git log` runs in the background behind a mktemp file
while the quick git calls execute and is joined with `wait` before emit, so the
stdout block keeps its content and order. Still read-only, still bounded, still
always exits 0: the backgrounded job is guarded with `|| true` and `wait`
cannot propagate a failure into the script exit.

# 9.5 (from 9.4) — ZCode only

OpenCode support removed: the `oc_harness.py` lane machinery, the SKILL.md
OpenCode lane rule and tool-name maps, the `z-tuning.md` OpenCode harness
section, and the `opencode/`-era history entries (9.1-9.3; see git history).
context.sh resolves the harness on its own, and lanes dispatch through the
ZCode Agent tool with the installed `z-explorer`/`z-researcher` agents.

# 9.4 — ZCode surface

- context.sh: zcode branch in harness detection (skill dir under `*/.zcode/*`);
  the zcode caps line prints the lane width (default 8, hard max 8) with no
  CLAUDE_CODE_* caps line.
- SKILL.md: the bootstrap scripts-dir loop names `~/.zcode/skills/z-brainstorming`;
  the TaskCreate fallback row names `TodoWrite`; Claude Code env/`Workflow`
  facts are scoped to Claude Code; the AskUserQuestion fallback covers ZCode.
- fanout-playbook.md: the `SendMessage` note covers ZCode.
- architectural.md: the `TaskStop` note covers ZCode.
- visual-companion.md: platform notes gain a ZCode entry.
- z-tuning.md: ZCode runtime section.

# 9.0 (from 8.0) — tuned for GLM-5.3 and GLM-5.3-Flash

The uploaded folder was named `z-brainstorming-6.3` but its SKILL.md and
CHANGELOG were the 8.0 content, so this build is numbered 9.0. Drop-in
replacement: same skill `name: z-brainstorming`, same hand-off to
`z-writing-plans`, same spec path.

## What GLM changes (and why each edit exists)

**Lane economics rewritten — the single biggest speed win.** On the GLM
coding plan `haiku` → GLM-5.3-Flash while `sonnet` AND `opus` both →
GLM-5.3. The old `sonnet`-for-judgment tier was therefore paying main-model
price and main-model latency for every "cheap" lane. R2 now defaults every
lane to Flash (~1.8× output speed, ~9× cheaper, 3× coding-plan quota) and
caps GLM-5.3 lanes at 2 — the ones whose conclusion picks the approach.

**Effort ladder (R3), new.** GLM-5.3 cannot disable thinking;
`reasoning_effort` is low/high/max, default max, and thinking tokens are
emitted before any tool call at ~63 tok/s. Max on a dispatch or merge round
is pure latency. The ladder puts `low` on mechanical rounds, `high` on the
design draft, `max` only on the approach choice.

**Forced batching (R4), new.** GLM emits fewer parallel tool calls per turn
than Claude unless given a count. Round 1 now opens by stating the number of
calls, with a recovery rule when only some land — re-issue as one batch, or
push the work into Flash lanes that batch internally.

**Explicit state carry (R5), new.** GLM's accuracy drops on long chains and
errors compound. Wide-and-shallow over deep chains, ≤4 tool calls per lane,
and a 5-line state restatement before each gate.

**Prompt shape reworked for GLM's training.** GLM is trained for brevity and
mishandles rigid XML-tag ceremony and behaviour-as-table. So: the
`<HARD-GATE>` XML block is now plain "R0"; every section is a numbered
imperative rule; behavioural tables became rule lists; tables survive only
for reference data (speeds, prices, caps, fallbacks). The content carried
over from 8.0 is ~13% tighter with no rule dropped; SKILL.md still ends
~7% larger overall (14748 → 15789 characters), because R2-R5 and the
fallback table are new rules that must fire on every run.

The lane prompts stay inline on purpose. Moving them to their own file
would make SKILL.md ~10% smaller than 8.0, but lanes are dispatched in the
same message that reads `architectural.md`, so the prompts have to already
be in context — pulling them out would push every fan-out into a second
round, which costs far more than the bytes save.

**Lane prompts rebuilt.** Numbered rules instead of prose; no tool
inventory (the harness injects tool schemas ahead of your text); tighter
budgets (4 code / 5 web tool calls); explicit word caps and exact output
labels, because Flash is verbose by default. The shared block stays
byte-identical with slice lines last — GLM caching is prefix-based, so one
changed character upstream costs the whole cache.

**Harness auto-adapt.** `context.sh` now prints `harness:` and `route:`
lines, the resolved model slots, and whether GLM slots are mapped. SKILL.md ends with a
fallback table for a missing Agent tool, AskUserQuestion, ToolSearch,
Workflow, `!` preprocessing, or TaskCreate — substitute, never stall.

**New file `z-tuning.md`.** Model slot table with measured speed and
price, the full `settings.json` for the z.ai route (including why each var
matters), the effort ladder rationale, a symptom → cause → fix table for GLM
failure modes, and the dated evidence behind all of it. Read only when
configuring the runtime or debugging a GLM-specific failure — it costs
nothing on a normal run.

**Reviewer and verifier lanes moved to Flash**, with the reviewer loop still
inline by default (a reviewer loop is a deep chain, which is exactly where
GLM degrades).

**Visual companion:** screens written at effort `low`; long mockup sets can
go to a Flash lane; note that Flash is natively multimodal and can read a
screenshot back, while GLM-5.3 is text-only.

**context.sh** also gained a single-line-`package.json` fallback for
`npm_deps`. Still read-only, still bounded, still always exits 0.

## Unchanged

R0 gate, the three paths and the one-way ratchet, the turn budgets, the
research rules and source tiers, `z-writing-plans` hand-off, spec path
`docs/specs/YYYY-MM-DD-<topic>-design.md`, the visual-companion
server, helper, and frame template.

## Setup

`z-tuning.md` §2. The short version: point `ANTHROPIC_BASE_URL` at the
z.ai Anthropic route, map `ANTHROPIC_DEFAULT_HAIKU_MODEL=glm-5.3-flash`,
raise `CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS` to 64, set
`CLAUDE_CODE_AUTO_COMPACT_WINDOW=1000000`, and allow WebSearch/WebFetch in
`permissions` so background lanes do not stall.

# 8.0 (from 7.0) — research-first, lane tiers, verified harness limits

Live context preloaded via `scripts/context.sh`; round discipline (round 1 =
everything nameable now, round 2 = fetches, round 3 = conflicts); T0/T1/T2
lane tiers; model tiering; architectural path cut from 3-4 to 2-3 human
turns; spec review moved from 4 reviewer subagents to a 5-lens inline
self-review; claim verifier, spec pre-draft and runner-up approach run
during the human's reading time; research-before-recommending rules, source
tiers, version-pinned queries; `Path:` classification line;
forced-diversity approach lanes; fanout-playbook with verified caps, waves,
Workflow template and failure handling.

# 7.0 (from 6.3) — speed-first rewrite

Hard turn budgets; "assume, don't ask"; merge rules; fanout-playbook.md;
progressive disclosure; bounded worker outputs; model tiering.
