---
name: z-ship-gate
description: Use when work is about to be committed or pushed - the final gate of a finished task, in FAST and SLOW alike. Before every commit or push it verifies the repo is fully green: run the CI checks or full test suite, fix every failure at the root cause, then delete the leftover and temp files the task created, and only then commit or push. Triggers on "commit and push", "commit this", "push to origin", "ship it", "commit đi em", "push lên origin", "xong rồi commit đi" - even when the user forgets to mention checking CI or cleaning temp files. Not for drafting a commit message from a diff: z-git-diff-summary does that.
metadata:
  models: glm-5.3-flash | deepseek-flash | glm-5.3 | glm-5.4 | deepseek-v4-pro | claude-sonnet-5.5
  harness: zcode | dsh
---

# z-ship-gate

Goal: nothing reaches git until the repo proves it works and the worktree holds only real
work. Three steps, always in this order. FAST and SLOW never skip the gate - they only skip
the questions. A small diff passes the same gate as a big one; debug logs and temp files
slip in exactly through "small" changes.

## Resolve the helper script (once, read-only)

`scripts/gate.sh` discovers the repo's CI commands and lists cleanup candidates, so no test
command is ever invented. Find it, then reuse `$G`:

```bash
G=""; for d in "<base dir>" ~/.zcode/skills/z-ship-gate ~/.agents/skills/z-ship-gate; do [ -f "$d/scripts/gate.sh" ] && G="$d/scripts/gate.sh" && break; done; [ -n "$G" ] || { echo "gate.sh not found"; exit 1; }
```

`<base dir>` is the "Base directory for this skill" line. Run it from inside the repo to
ship. The script only reads and prints; everything it suggests still runs through Bash.

## Step 1 - Green before git

1. `sh "$G" ci` prints the commands it found in CI configs, Makefiles and manifests, one
   `CMD:` per line plus a `PICK:` default. Run the picked command via Bash; a different
   listed `CMD:` is fine when it covers what the task touched. On `NO_CI_FOUND` use the
   repo's documented test command (README, AGENTS/CLAUDE.md, CI config); if none exists,
   say so and ask - never invent one.
2. Long suites run in background. The gate ends only when the command exits 0. Evidence in
   the final report: the command and its exit code.
3. Red build = the code is wrong. Fix at the root cause (hypothesis, experiment, verify);
   never skip, xfail, loosen assertions, raise timeouts or mock the thing under test to get
   green. The same approach failing 3 times: stop and report the error, the attempts and
   what is needed.
4. Remote CI (GitHub Actions, GitLab CI, ...): the local suite is the pre-push gate; after
   push, watch the run (`gh run watch` or the CI page) and fix a red run the same way. A
   push is not done until remote CI is green.

## Step 2 - A worktree with only real work

1. `sh "$G" leftovers` lists untracked files (and junk-looking gitignored entries) with a
   `TEMP?` mark on likely temp names. Delete only what THIS task created: one-off scripts,
   scratch notes, debug dumps, throwaway fixtures, downloaded archives.
2. Never delete a file that existed before the task or that cannot be attributed to it.
   Unsure = keep the file and name it in the final report; cleanup is never rushed.
3. Scan the diff once: no debug prints, no secrets, no dead code, no unused imports,
   validated inputs at trust boundaries.
4. `git status` shows exactly the task's files before anything is staged.

## Step 3 - Commit, then push

1. Stage exact paths - never `git add .` or `-A`. Commit under the user's own git identity;
   never add AI co-author or session trailers.
2. Message: imperative subject <= 72 chars mirroring the repo's recent subjects
   (`git log --oneline -5`); body bullets only for non-obvious why. For a bilingual change
   summary plus a drafted message, run z-git-diff-summary first, then come back here.
3. Push only when the user asked or the repo's standing instructions say so (some repos
   demand an immediate push to main after each task). Never force push, never rewrite
   pushed history, never push to another user's branch without permission.

## Modes

- FAST: decide every open choice yourself and keep moving - but the gate is not a decision:
  red CI or unattributed files stop the commit, not the pace.
- SLOW: same order; the final report adds what was verified, what was deleted, and what was
  deliberately left in place.

## Don'ts

- Skipping a step because the change is small.
- Inventing a test, lint or build command; discovery or documentation only.
- Committing while a check is still running, or "probably fine" pushes.
- Deleting anything not created by this task.
- Reaching green by weakening checks instead of fixing the cause.
