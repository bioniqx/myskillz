# FAST

The human-readable FAST contract. Nothing reads it at runtime: the `open`
prelude already printed the binding `NEXT: PACE fast`. It does not replace
`check.py`, `commit-red`, or a high-risk review. Do not change a model id or
a thoughtLevel. `PACE: direct` and `PACE: short` are already faster than this
file; if the prelude printed either, follow that `NEXT` and stop reading.

## 1. open already picked, approved, and chained

`open` ran `ask.py fast --request <the request>` inside itself: the single
option (the request) is written, the scored leader is picked, `chain.json`
records `"mode": "fast"` and `"continue": true`, and the printed `RESULT
approve yes` satisfies the approval gate. Do not re-run `ask.py fast`, run
`check.py approve`, ask a question, read `architectural.md`, or dispatch
explorer, researcher, drafter, or breaker. A missing preference is one line
in the spec.

Three stops are not choices. Say each in one line, then keep going on
everything else:

- `git stash push -m z-fast` was already tried once and init still refuses the dirty checkout.
- The harness says the agents were installed this session and cannot load until a new session.
- The next action would force-push, deploy, rewrite history, migrate production, or delete data.

An open design choice is yours: weigh the options on what you read, take the
best one, and say the pick and its assumptions in one line each. Nobody is
asked.

## 2. One slice, then the engine

Do not write the eight-heading spec. Do not call z-writing-plans. A
design-only request stops after a short answer. A request that asks to
build writes `.claude/dev-team/plan.md` in this same turn: one json fence,
`profile` balanced (not turbo or spike), `commands.test` and
`commands.test_file` copied from the repo (not `none`),
one slice for one behavior, at most 3 slices when their files do not
overlap. Each code slice names its source file, its test file, and
testable criteria. Then run the `DEVTEAM:` command as `start` on that
plan and follow the printed `LAUNCH` and `WATCH` lines.

## 3. Build, finish

z-dev-team runs `devteam start` (init reads the fast chain) and loops
`devteam next` until `devteam finish`. The plan is one slice for one
behavior, and at most 3 slices when their files do not overlap. Each code
slice is one lite lane with a 10-turn ceiling, including a high-risk slice:
tests committed first, then the code, tests frozen after `commit-red`. A
retry stays on that lane. The second miss is the main thread, not
`z-programmer-strong`. Do not add a reviewer and do not split RED and GREEN.
Do not weaken a test, a gate, or a footprint. The first WATCH is
120s and stops only a lane that never started. The next sleep is the stall,
not another 120s poll.

After `devteam finish` succeeds, commit from the repo root. Do not commit
before that. Written code is not done until the real check passed in this
session; one that fails or cannot run means NOT DONE, so fix it or stop and
say so. Run `handoff.py fast-done --check <the command that proves the change
works for real: the test command, and the app, CLI or page when the change has
one> --message-file <msg> --gitlab-file <note> -- <paths this task changed>`.
`fast-done` runs that check and stages nothing when it is missing, fails or
cannot run. Both files are English. `<msg>` is the
git commit subject plus a short body. `<note>` is the GitLab description, 4
to 8 lines: what changed, why, and how to tell it works. Show the printed
`COMMIT` and `GITLAB` blocks in the chat, each in its own fence, so the user
can copy them. Do not push. Do not amend. A path the engine already committed
is not a second commit.

Answer a `BLOCKED` lane from the plan and SendMessage it. If init refuses a
dirty checkout, `git stash push -m z-fast` once and retry init once.
