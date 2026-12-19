# Fan-out Playbook — up to 3 concurrent lanes (default 2, hard max 3)

Read when planning a wave-based fan-out (more than `lanes=` lanes in total), or when a fan-out fails. Goal: the
whole exploration costs one tool round plus background time that overlaps
the human's reading time.

## Contents

Capacity facts - Width in 10 seconds - Partition — one axis per lane, no overlap - Dispatch - Failure handling - Merge protocol (in your head, not a doc) - Overlap with human wait

## 0. Capacity facts

- Lane width: `lanes=` in Live context (default 2, hard max 3). Fewer, fuller
  lanes beat many tiny ones.
- Subagents: never more than `lanes=` at once. A wider wave hangs on ZCode:
  the extra `Agent` call fails with "Concurrent subagent limit reached" or
  sits until the poll. Do not retry that call. HTTP calls inside a script
  stay at 8; that number is not an Agent cap.
- Subagents run in the background in interactive sessions; results arrive
  as completion notifications. They have WebSearch/WebFetch but not
  AskUserQuestion. Flat fan-outs keep merging and cost under your control.
- Direct Read/Grep/Glob/WebSearch/WebFetch calls are not subagents and do
  not count toward the cap.
- Live context prints the caps actually in force. Trust it over this page.

The cap is `OC_MAX_LANES` (1..3, default 2); Live context prints it as `lanes=`. Skill
`allowed-tools` pre-approve only the invoking turn; background lanes
follow session permission rules, which is why WebSearch/WebFetch belong
in the settings allow-list.

## 1. Width in 10 seconds

All counts assume lanes follow the session model (SKILL.md R2).

| Task | Direct calls | Code lanes | Web lanes |
| --- | --- | --- | --- |
| Spike | 2-6 (incl. 2-4 web) | 0 | 0-1 |
| Bounded, small repo | 3-10 | 0-2 | 0 (direct web instead) |
| Bounded, large or unfamiliar repo | 5-10 | 2-4 | 0-2 |
| Architectural, single service | 5-10 | 4-8 | 2-4 |
| Architectural, monorepo | 5-10 | 8-12 | 4-8 |
| Broad web landscape | 4-8 | 0 | 4-8 |

Lane counts above `lanes=` run in waves of at most `lanes=` concurrent lanes.

Size bands from Live context (`tracked=`): under 1k files small, 1k-20k
medium, over 20k or several manifests is a monorepo. Published research
scaling rule: one agent with 3-10 calls for a simple fact, 2-4 agents with
10-15 calls for a comparison, 10+ only for genuinely broad questions. The
known failure is spawning dozens of agents for a simple query. Do not.

Wide fan-outs multiply token use and hit quota sooner. Flash's 3× quota
and ~9× lower price is what makes 12-20 lanes (in waves of `lanes=`) affordable — the same
fan-out on GLM-5.3 lanes is not. Width must still buy a saved human turn
or a better decision.

## 2. Partition — one axis per lane, no overlap

Code axes: by subsystem or package; by concern (auth, persistence,
messaging, config, errors, tests, CI/deploy, observability); by artifact
(README/ADRs/specs, migrations, API schemas, TODOs); by open question from the scope check.

Web axes — pick only those the decision needs:

1. Official docs + changelog for the key tech at OUR version and at
   latest: breaking changes, deprecations, new built-ins that replace
   custom code.
2. The current recommended pattern for the problem (maintainer guides,
   RFCs, reference architectures).
3. Pitfalls: open and closed issues, security advisories and CVEs,
   migration reports.
4. Alternatives landscape: candidates and maintenance signals — last
   release date, release cadence, open-issue trend, license. Stars are
   not quality.
5. Performance and cost evidence: benchmarks with methodology, provider
   limits and pricing pages, always dated.

Every lane prompt names its slice AND the sibling slices so it stays out.
Vague boundaries are the main cause of duplicated work between lanes.

## 3. Dispatch

- One message: all direct calls + all `Agent` calls (≤ cap).
  Load deferred tools first: ToolSearch goes in this message, and batched
  TaskCreate joins only if it is already loaded. State the call count
  first (SKILL.md R4) and then make every one of them.
- The shared prefix is the agent file, identical for every sibling of
  that type. The user message is only the R11 slice, question last.
  Do not paste the lane rules again.
- Model per lane: none. Code lanes dispatch z-explorer, web lanes
  z-researcher, approach drafts z-drafter, attacks
  z-design-breaker. Every lane follows the session model (SKILL.md R2);
  an agent file carries a thoughtLevel line and no model id.
  `decide.py score` prints the pick; the main thread renders it.
  Under SLOW the z-arena bracket replaces the drafter and breaker lanes
  (`arena-slow.md`): only the code/web fact lanes are dispatched here.
- **Lanes over the cap → waves.** Dispatch the highest-value lanes first
  (the ones that can change the approach set), then refill in batches as
  completions arrive. Each wake-up costs a main-model turn, so never
  refill one at a time.

## 4. Failure handling

- "Concurrent subagent limit reached" → do not retry the call. The cap in
  Live context was wrong or other agents are running; continue in waves.
- Lane denied WebSearch/WebFetch (background permission rules) → do its
  1-2 decisive fetches yourself; suggest allowing WebSearch and WebFetch in the ZCode permission settings.
- Rate limit, 429, or empty result → halve the remaining wave; re-dispatch
  only lanes whose answer the design still needs. Under SLOW nobody is
  asked: there is no lane budget, so dispatch every lane you will cite,
  in batches, or decide the point and record it (SKILL.md R6).
- Lane stopped at its turn limit with partial output → continue it with
  `SendMessage`, which keeps its context, instead of spawning a fresh one.
  On ZCode `SendMessage` exists: only if the send
  fails should a fresh lane be re-dispatched as fallback, with the
  partial output pasted in and the remaining budget stated.
- Lane returns off-contract prose (common on Flash) → take what is usable.
  Do not re-run it for formatting.
- Tool-call parse errors from a self-hosted GLM server → a serving-stack
  bug, not a prompt bug. See `z-tuning.md` §4.

## 5. Merge protocol (in your head, not a doc)

1. Read results in arrival order; keep a scratch list of `path:line` facts
   and `claim — URL — date`.
2. Conflicts between lanes or sources → one direct check (Read, or
   WebFetch asking for the exact passage) batched into your next message.
   Prefer the newer primary source that matches our version.
3. UNKNOWN or UNVERIFIED → under SLOW one more lane, or a decided
   default labelled unverified in the spec and the summary (SKILL.md R11).
   A new exploration round only if the design cannot be drafted without it.
4. Do not summarize the exploration to the user. Show the design with
   inline citations.

## 6. Overlap with human wait

| Message you send | Leave running |
| --- | --- |
| Under SLOW: no question; the next message is the design | every lane: no lane budget, dispatch every lane you will cite, in batches |
| Design message | nothing. Extra lanes wake a full thinking pass (SKILL.md R8) |
| Spec review gate | nothing — the user's edits change the input |
