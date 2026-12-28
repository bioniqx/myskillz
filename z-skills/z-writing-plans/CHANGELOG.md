# z-writing-plans v9 (GLM edition) - what changed from v8

**SLOW commits without a summary file (2026-12-28):** `handoff.py slow-done` no longer takes `--summary-file` and never writes `.done-slow/`; the summary table stays in the chat. It runs the check and commits the named paths like `fast-done` (a named folder still covers the dirty files under it; a read-only run with no paths commits nothing). The R5/R7 wording carries the same contract.


**FAST hands the plan to dev-team (2026-12-03):** on the FAST chain `check` no longer asks for the slices JSON by hand. Its NEXT runs `devteam.py adopt <plan>`, which maps every task to one slice and points each lane at its own task body, then `devteam.py start dev-team/plan.md` in the same turn.

**SLOW is fully automatic (2026-11-27):** under SLOW nobody is asked. It replaces the 2026-11-26 entry below. The R7 pointer carries the new contract: quality first, the best approach is chosen and carried out without approval, the change is reviewed and fixed until a review is clean, and `handoff.py slow-done` files the summary table under `.done-slow`. R3 settles an open point in the spec from the code or one web lane (generic terms only) and writes the answer into the plan. R5 continues the chain to z-dev-team in the turn `OK assembled` prints, without a question and whatever `chain.json` says; only a design-only request stops at the plan. The last skill commits after its own review through `handoff.py slow-done`. `plan_tool.py` is unchanged: repairs 3, the wide-contract split, the atom assertion lint and the inline path refused under a slow stamp are as before.

**SLOW asks and waits (2026-11-26):** the R7 pointer says that under SLOW nothing is assumed: the run asks, then ends the turn and waits for the reply. No command changes.

**Audit fixes (2026-11-25):** `doctor` and `setup` name the key the pinned provider reads (`DEEPSEEK_API_KEY` under the deepseek pin) and `doctor` prints the model ids the pin selects; the tier rule says a pro pin runs its own id; a stale `fast.md` pointer and the pattern-file count are corrected; the tuning doc dates its numbers, names the key files it reads and the 100KB body limit; the reviewer agent and prompt agree on five questions and on the `Status: Approved` reply. The v9 baseline below keeps the flags it shipped with: today `setup` takes only `--apply` and installs the three agents into `~/.zcode/agents/`, and the client does not read `ANTHROPIC_BASE_URL`.

**Six session models in R6 (2026-11-25):** R6 names the third pro id, glm-5.4, next to glm-5.3 and deepseek-v4-pro; the metadata models line and the tuning table list six ids. The lane still follows the session model; no agent file names a model.

**Five session models in R6 (2026-11-19):** the R6 speed rule stops listing only the two flash models and drops the denylist that named the pro models as forbidden switches — the lane now follows the session model's flash tier through `~/.zcode/z-flash` (glm-5.3-flash or deepseek-flash), or the pin names a pro id (glm-5.3, deepseek-v4-pro) and the lane runs that model; promotion to a bigger session model stays out. The lane's model ids and thoughtLevel are unchanged.

**FAST check folds the handoff (2026-11-17):** `plan_tool.py check` prints the `HANDOFF z-dev-team` block itself when the plan passes and `.brainstorm/drafts/chain.json` says mode fast plus continue true, naming `devteam start` directly (init reads the fast chain when the pace file is absent). The separate `handoff.py next --event plan-ready` call is gone from the FAST path. Model ids and thoughtLevel are unchanged.

**Short spec skips the writer fan-out (2026-11-16):** a spec of 80 lines or fewer prints `PACE: short`. The plan, including task bodies, is one write plus `check`. `build` stays the path for a longer spec. Model ids and thoughtLevel are unchanged.

**One opening call (2026-11-13):** call 1 is `handoff.py open --spec`. It routes and runs `brief` in the same process. Contracts and `build` are still the next two calls. Model ids and thoughtLevel are unchanged.

**FAST chain (2026-11-12):** when `.brainstorm/drafts/chain.json` contains `"mode": "fast"`, R5 asks nothing. Repair every `ERR`, re-run build, and hand off to z-dev-team in the turn `OK assembled` prints. A request that only asked for a plan still stops here.



**Stop at the plan (2026-11-11):** `OK assembled` ends the skill. It reports the path and stops. It does not execute the plan in this session, and it does not ask which of three execution styles. The handoff to z-dev-team runs only when `.brainstorm/drafts/chain.json` says `"continue": true`, or the user's latest message tells this skill to implement the plan it just wrote. A request that only asked for the plan stays here. `build --repairs` stays 2, inside the build process. Model ids and thoughtLevel are unchanged.



**Flash closers (2026-11-06):** every plan lane is GLM-5.3-Flash. `deep` is max effort on Flash, not a bigger model. `injectAgentsMd` is false so the brief is the only instruction. An uncovered heading, an atom with zero or two homes, an `(existing)` symbol missing from a `Read` file, and a review rewrite that drops an assertion are engine `ERR`s. One wide-task split runs inside `build`.

**Sibling router (2026-10-27):** `scripts/handoff.py` is vendored from `_shared/handoff.py`. Call 1 runs `route --self z-writing-plans` first. A `plan-ready` exit runs `next` and follows `NEXT:` into `z-dev-team`. The plan file stays free of skill names (R8).



**Parity repair:** the linter functions scan, fence_mask, files_block, commit_errors, allow_hit, apply_marks, cmd_wait and contract_hashes are re-synced from the original; the inline threshold is N <= 1; the handoff restores the z-dev-team adoption offer and "(recommended)"; the reviewer prompt holds one format block with a consuming step for "Unfixable (needs contract change)".

**Concurrency:** every model-call fan-out (script threads, writer and reviewer dispatch, `PLAN_MAX_WORKERS`, `PLAN_LANE_WIDTH`, `--workers`, `--agents`, subagent-cap env vars) is capped at 8, the provider limit on concurrent API calls; the 4-task writer group size is unchanged.

**Fixes:** (WP5) Bootstrap checks the skill locations in a fixed order and exits with a clear error on a miss (no `python3 "" brief`).

**ZCode hardening:** the zcode dispatch headers name the `z-plan-task-writer` agent (or the `general-purpose` fallback) with no `subagent_type=`/model-alias jargon and real ids only where a model must be named; `agent_file("zcode")` gains `maxTurns: 16`; SKILL.md R9 scopes `ANTHROPIC_BASE_URL` to Claude-compatible harnesses; the z-tuning key list includes the v2 credentials file and the body-cap claim is labeled unverified.

**Post-v9 (2026-10-08):** `setup --harness zcode` no longer renders `z-plan-task-writer` from an inline template — it copies all three `agents/*.md` (`z-plan-task-writer`, `z-plan-task-writer-deep`, `z-plan-reviewer`) verbatim; the files carry final ZCode frontmatter and are the single source of truth, and `install-zcode.sh` installs them the same plain-copy way.

**thoughtLevel (2026-10-08):** `z-plan-reviewer` moves `high` → `max` — review dispatches route to the deep lane (`glm-5.3` + `max`), so the reviewer vets deep-tier task bodies at the depth they were written; the writers keep their tier efforts (`std` high, `deep` max).

**Parallel recon (2026-10-10):** `brief` runs its read-only recon steps (git log / ls-files / status, conventions reads, inline pattern-file reads, spec read, `pick_patterns` candidate reads) through the shared `pmap` pool via a new `run_recon` helper; the cap stays 8 and the printed output is byte-identical.

**Review overlap (2026-10-10):** `build` submits each picked task's review as soon as its writer finishes (right after the `.ok` mark) instead of after every writer completes; a tripped shared budget now also stops new review submissions; failed writes still skip review and the failure report and exit codes are unchanged.

**Protocol alignment (2026-10-11):** contracts gain an Out-of-scope line and a Rollback line next to Goal; contract rule 3 forbids third-party symbols recalled from memory; body-rules adds edges-are-concrete-tests (rule 16), no-weakened-tests (rule 17) and verified-third-party-symbols (rule 15 extension); the reviewer agent and the reviewer prompt check edge coverage, weakened tests and unverified third-party calls.

Target at the v9 release: GLM-5.3 and GLM-5.3-Flash, running in ZCode.

## The structural change: parallelism moved out of the model's turn

v8 asked the orchestrator to emit up to 64 subagent calls in one message. Two
facts break that on this target:

1. GLM emits far fewer parallel tool calls per turn than Claude - two is a
   commonly observed ceiling. A 64-call message quietly becomes a trickle.
2. Every agent dispatch is a full model turn, so a wide subagent fan-out
   spends exactly the turns the tools were built to remove.

v9 puts the fan-out inside `plan_tool.py`: one `build` call opens up to 8
threads and sends one request per task straight to the coding endpoint. No
subagent, no per-writer system prompt, no tool round trips, and lint plus repair
run in Python. The agent lane is kept as an automatic fallback for anyone
without a key, and ZCode's parallel foreground subagents still serve it well.

## Pipeline: 10+ calls -> 3

| | v8 | v9 |
|---|---|---|
| Load context | skill-load `!` injection + a message of parallel reads | one `brief` call, spec body and pattern files already inlined |
| Contracts | 1 write + `contracts` + fix loop | 1 write |
| Bodies | dispatch + `wait` + re-dispatch + `review` + `wait` + `assemble` | one `build` call |

`brief` replaces Phase 0 entirely: it prints the repo snapshot, the spec heading
map, the numbered spec body, the conventions file and three or four
auto-selected pattern files ranked by recency, test-ness and spec-keyword
overlap. No harness injects `!` commands into a skill, so call 1 is an
explicit shell call that also resolves the tool path across the skill dirs.

## GLM-specific tuning

- Tier routing rewritten for the real z.ai model map: `light` and default go to
  glm-5.3-flash at effort low and high, `deep` to glm-5.3 at effort max. `opus`
  is never requested - the route maps it to the same model as `sonnet`.
- Effort, not model choice, is the latency dial on an always-thinking model, so
  `Tier` is documented as the main speed control.
- Every writer request in one build shares a byte-identical system prefix
  (rules, plan header, Global Constraints, References, inlined reference files)
  so prefix caching hits from the second request onward.
- Prompts are numbered plain-text rules: no XML ceremony, no behavior tables.
- Writer output is bounded by explicit start and end markers, because Flash runs
  verbose.
- Retries handle 429 and 5xx with jittered backoff, and a shared failure budget
  aborts the whole fan-out fast when the endpoint is down instead of every
  worker retrying slowly.

## Quality kept, and slightly raised

- The deterministic linter is unchanged and still the backbone: structure,
  placeholders, portability, file ownership, produced signatures, step
  numbering, Run/Expected pairing, `git add` scope, and Python/JSON/TOML/bash/JS
  syntax checks.
- Each writer now gets up to two automatic repair rounds inside the script,
  with the exact lint errors fed back - failures that used to need a
  re-dispatch turn are gone.
- Risk-based review still runs (deep tier, long body, many consumers, lint
  warnings), also 8-wide, and a rewritten body is accepted only if it lints at
  least as well as the one it replaces.
- Portability scan now also rejects harness and vendor names (ZCode, GLM, …)
  inside a plan.

## New commands

- `brief` - everything Phase 0 used to need, in one call.
- `build` - validate, fan out, lint, repair, review, assemble, clean.
- `doctor [--ping]` - lane, key source, base URL, protocol, models, concurrency,
  live probe.
- `setup [--harness zcode|claude] [--apply]` - installs the fallback
  subagent in the right place for the detected harness.

`contracts`, `wait`, `review`, `assemble`, `check`, `lint-task` and `hook-lint`
are unchanged in behavior and still drive the agent lane.

## Install

1. Unzip into one of:
   - `~/.zcode/skills/z-writing-plans/`
   - `~/skills/z-writing-plans/`
2. `export ZAI_API_KEY=<key>` and
   `export ANTHROPIC_BASE_URL=https://api.z.ai/api/anthropic`
3. `python3 <skill>/scripts/plan_tool.py doctor --ping`
4. Optional: `python3 <skill>/scripts/plan_tool.py setup --apply` for the
   agent-lane fallback subagent. Invoke the skill with `$z-writing-plans`.
