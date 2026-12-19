# SLOW: z-arena checks the decision before implementation

Read once under `PACE: slow` (full and Width short). The arena stage replaces
the drafter and breaker waves, the score/close step, and the later QC passes
listed at the end. Nothing here asks the user.

## Size and branch

- Default **6 opponents** (2-7 allowed, always under 8); Width short uses 4.
- Width direct (one named file, obvious edit) has no design decision, so it
  skips the arena; every other SLOW task (full and Width short) runs it.
- Every phase runs its briefs in parallel in one wave: the HTTP runner uses
  at most 8 concurrent calls and no main-thread round-trips, or the Agent
  fallback launches all jobs of a phase in ONE message with wave=agents.
- Launch the HTTP runner as a **background branch** (`run_in_background:
  true`) after the fact lanes return, then end the turn. Do not poll it.
- All arena files live under `.brainstorm/drafts/` (allowed before approval).

## Steps

1. **Facts first.** Round 1 stays: `decide.py atoms` on the request and the
   fact lanes (at most the printed `lanes=` cap in one message). Freeze the
   atoms into the ledger with `decide.py atoms-check --source
   .brainstorm/drafts/request.txt --ledger .brainstorm/drafts/ledger.json`
   (ATOM lines from `atoms` on stdin), so the arena gate checks every MUST
   requirement. When the lanes return, `check.py intake --root <repo>` on
   their findings and claims, `decide.py add` once per kept finding, and
   `decide.py prove --cap 8 --ledger .brainstorm/drafts/ledger.json` on the
   load-bearing web facts. The prelude saved `.brainstorm/drafts/request.txt`
   and `context.txt`; if the ledger has no atoms yet, `arena.py prepare`
   extracts them mechanically from `request.txt` and stores them there.
2. **Prepare.** Run:

   ```bash
   python3 <skill_dir>/scripts/arena.py prepare --agents 6
   ```

   It builds `.brainstorm/drafts/arena-task.md` from the request, frozen
   atoms, ledger facts and live context, initializes `.brainstorm/drafts/arena`
   (seed recorded, prompt/rubric copied) and prints `ARENA READY dir=...`.
   Use `--agents 4` for Width short. If the dir already has an arena, pass a
   fresh `--dir` (for example `.brainstorm/drafts/arena-2`), and pass that
   same dir to the later commands.
3. **Run as a background branch.** Launch:

   ```bash
   python3 <skill_dir>/scripts/arena.py run --dir .brainstorm/drafts/arena
   ```

   with `run_in_background: true`, then end the turn. On completion it prints
   `ARENA DONE ...` and writes `.brainstorm/drafts/arena-result.json`.
4. **If `ARENA-NO-KEY`** (no API key on this harness): run the z-arena Agent
   lane on the initialized dir. Read `../z-arena/SKILL.md`; use the same
   `arena.py` wrapper for every bracket command:

   ```bash
   python3 <skill_dir>/scripts/arena.py next --dir <dir>
   python3 <skill_dir>/scripts/arena.py prompts <phase> --dir <dir>
   # launch every listed job in ONE message: subagent_type general-purpose,
   # prompt "Read <prompt path> and follow it exactly. It is your whole brief."
   python3 <skill_dir>/scripts/arena.py collect --dir <dir>
   python3 <skill_dir>/scripts/arena.py advance --dir <dir>
   ```

   Loop on `next` until it prints `DONE`; never edit a brief, never give one
   competitor a different task, never read solutions/attacks/verdicts during
   the run, and never pick a winner yourself. Then finish with `result`.
5. **Result.** Run:

   ```bash
   python3 <skill_dir>/scripts/arena.py result --dir <dir>
   ```

   It verifies the champion solution and every frozen MUST requirement, then
   writes `.brainstorm/drafts/arena-result.json` (champion id, solution path
   and sha256, rounds, opponents, survived attacks, atoms checked). Read ONLY
   the champion solution it prints. A `FAIL arena ...` is repaired by fixing
   the task in a new `--dir` after `prepare`; never edit the champion by hand.
6. **Chain (SLOW approval).** Run:

   ```bash
   python3 <skill_dir>/scripts/ask.py chain --ledger .brainstorm/drafts/ledger.json --arena .brainstorm/drafts/arena-result.json
   ```

   It picks the champion id, writes `chain.json` (`mode: slow`, `arena:
   true`) and prints `RESULT approve yes`. No certificate, a stale sha256, a
   tampered solution, or opponents outside 2-7 is refused with the repair.
7. **Design note and spec.** Write the design note from the champion (state
   the pick id, why it won, the assumptions it decided, Out of scope; no
   question mark), then `check.py send --ledger
   .brainstorm/drafts/ledger.json --pick <champion id>` until `fail=0`.
   Write the spec from the champion and run `check.py spec <path>`; FAILs
   are fixed in place. Then follow R13: implement a Bounded change here
   (tests first), or `handoff.py next --self z-brainstorming --event
   architectural-approved` to `z-writing-plans`.

## What the arena replaces (later QC cut)

When the certificate is valid, skip:

- three `z-drafter` lanes and every `z-design-breaker` lane;
- `check.py close`, `decide.py score` and the extra reverse-fact breaker;
- the spec five-lens inline self-review and escalated spec reviewers
  (`check.py spec` stays);
- the extra `z-spot-reviewer` pass on a Bounded SLOW build;
- the extra `z-code-reviewer` pass after `devteam finish` (the chain's
  `arena: true` tells z-dev-team to skip it; the engine's own review and
  checks stay).

Keep every deterministic gate: atoms, fact intake/prove, `check.py send`,
`check.py spec`, the test suite, the Width short mutant gate, and the
`handoff.py slow-done --check` real check.
