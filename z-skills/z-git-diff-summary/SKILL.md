---
name: z-git-diff-summary
description: Use when the user wants to understand or summarize what the current branch changed versus the main branch — describing what the new code does, drafting a commit or PR/MR message, or reviewing branch changes before committing. Triggers on requests like "so sánh với main", "tóm tắt thay đổi", "mô tả code đã làm gì", "viết commit message", "what did this branch do", "summarize my changes vs main".
argument-hint: "[base-branch|tag|sha]"
allowed-tools: Read Bash(bash *gather.sh*) Bash(python3 *handoff.py*) Bash(git diff *) Bash(git log *) Bash(git show *)
metadata:
  models: glm-5.3-flash | deepseek-flash | glm-5.3 | glm-5.4 | deepseek-v4-pro | claude-sonnet-5.5
  harness: zcode | dsh
---

# z-git-diff-summary

Goal: diff **merge-base(fresh base) → working tree** (committed + staged + unstaged + untracked), then output **Part 1 change summary — Vietnamese first, English right below** + **Part 2 English commit message**.

**Sibling handoff, in front of gather.** One call does both. The user request is the stdin. A previous `FROM-LINE` stays first. `OPEN: routed` means follow `NEXT:` and do not read the diff. `OPEN: stay` means the prelude is the gather output.

```bash
H=; for d in "<base dir>" ~/.zcode/skills/z-git-diff-summary .zcode/skills/z-git-diff-summary .agents/skills/z-git-diff-summary ~/.agents/skills/z-git-diff-summary; do [ -f "$d/scripts/handoff.py" ] && H=$d/scripts/handoff.py && break; done; [ -n "$H" ] || { echo "z-git-diff-summary: handoff.py not found"; exit 1; }
python3 "$H" open --self z-git-diff-summary <<'EOF'
<user request. A FROM-LINE stays first.>
EOF
```

`<base dir>` is the "Base directory for this skill" line. The heredoc is the user request. Empty stdin does not route. If the user named a base (branch, tag or SHA), add `--base=<base>` on that same python3 line. A base that is not `^[A-Za-z0-9][A-Za-z0-9._/-]*$` is ignored and the last `NEXT:` tells you to ask; under SLOW the default base is used instead and the prelude says so. Do not run `gather.sh` yourself, and never run git commands one by one. `GUARD` lines bind the whole task. When the prelude prints `PACE: slow`, follow that `NEXT`. Under SLOW nobody is asked: quality first, the best approach is chosen and carried out without approval, the change is reviewed and fixed until a review is clean, and `handoff.py slow-done` commits the paths this task changed; the summary table stays in the chat. Under SLOW the answer ends with `handoff.py slow-done` with no paths: no file changed, so no check, no notes, nothing is committed, and the summary (Vietnamese: one table with the columns the idea, what was done, what verified it, then a `Leftovers:` line and a `Rollback:` line) stays in the chat. After the summary, `next --event bug` or `implement` only when the user wants that job. When a later step is a job this skill does not do, run `handoff.py call --self z-git-diff-summary --to <skill>` and follow `NEXT:`. When a lane needs another skill's agent, run `handoff.py agents`, then `handoff.py borrow --self z-git-diff-summary --agent <name>`. `AGENT` is one Agent call with that `subagent_type` and the printed `PROMPT`, and no `model` parameter. `HANDOFF` means follow `NEXT:` and do not dispatch that agent. Subagents do not load skills and do not borrow. Numbers in the answer come from the gather output, never from memory.

## Context — gather it first (one tool call)

`open` already ran `gather.sh`. The script resolves the base with `git rev-parse`, so a branch, tag or SHA all work.

What the script already did (don't redo): background `git fetch` of only the base branch (6s hard timeout, no prompts, skipped if fetched <5 min ago and for a tag or SHA base) · speculative diff on the cached base in parallel (reused when merge-base is unchanged) · untracked files included · lockfiles/generated/minified/`*.meta`/dist excluded from content but listed in NUMSTAT · ticket parsed from branch · diff pre-split into chunks that each fit one Read.

## Act on the markers — pick the fastest path

| Marker | Action |
|---|---|
| `GATHER_FAILED` | The script couldn't create its temp dir. Fall back to a manual `git diff` against the base branch. |
| `NOT_A_REPO` / `EMPTY_DIFF` | Say so in one line. Stop. |
| `NO_BASE` / `NO_MERGE_BASE` | Ask the user for the base (branch, tag or SHA), validate it as described above, then re-run once. Under SLOW nobody is asked: say the marker in one line and stop. |
| `WARN_STALE_BASE*` / `WARN_BASE_ARG_IGNORED` | First line of the answer = one-line warning. Continue. |
| `BASE=immutable` | The base is a tag or a SHA; nothing was fetched. Continue. |
| `(detached HEAD)` | Mention it; continue. |
| `ONLY_NOISE_OR_BINARY` | Describe from NUMSTAT paths. |
| `MODE=INLINE` | Diff is above. **Write the answer now** — no more tool calls. |
| `MODE=READ` | **One message, all Read calls in parallel** (one per chunk path). Then answer. |
| `MODE=FAN_OUT` | Step below. |

### FAN_OUT (big diffs only)

In **ONE message**, launch one lane per listed chunk (at most the count gather printed, which is 2 on FAST and 3 on SLOW; they run concurrently) plus the WATCH sleep open printed, then end the turn. On LANE-WATCH follow that line: stop only a lane that never started, retry it once, then write that chunk on the main thread. A lane that has started stays until the stall. The next wave starts when a lane returns or is stopped, not on a poll. Syntax:
- ZCode — `Agent` tool: `subagent_type: general-purpose`, description `diff chunk NNN` (do not pass a model; the lane uses the session model).
Prompt (fill path):

> Read-only. Read `<chunk path>` fully (if the Read is truncated, continue with offset until the end). It is a git diff of one area of a branch. Reply ONLY with ≤10 bullets, ≤150 words, no code, no line numbers:
> `AREA: <feature/area name inferred from paths+code>`
> `- OLD→NEW: <behavior change a user/operator would notice>` (or `- ADD:` / `- REMOVE:` / `- INTERNAL:` for refactor-only)
> `- RISK: <migration, API/contract change, deleted behavior, config/env, secrets/auth change, weakened or removed tests, changes unrelated to the ticket>` (only if real)

Then synthesize from lane bullets + `INTENT` + `NUMSTAT` only. Never Read chunks yourself in this mode; if one summary is unclear, re-dispatch just that one lane in your next message.

In FAN_OUT, show the lane table in the launch message and again above Part 1 of
the answer — one row per chunk lane. It is the one allowed exception to the
output contract. INLINE and READ modes answer in a single turn: no table.

| Lane | Trạng thái |
| --- | --- |
| chunk 001 auth + session | đang chạy |
| chunk 002 payments | đang chạy |
| chunk 003 UI polish | đang chạy |

`xong` when the lane returned, `đang chạy` while in flight, `thất bại` for a
lane whose return is unusable (re-dispatch it).

## Output contract (both parts, this order, nothing else)

**Part 1 — Mô tả thay đổi (song ngữ: tiếng Việt trước, tiếng Anh ngay dưới — khối tiếng Anh là bắt buộc)** for PM/QA/manager, non-technical:
1. One-sentence summary of what the branch delivers, from the player's/operator's side.
2. Groups named by **user-facing feature** (e.g. "Vòng quay Rush", "Ví tiền") — never file/class/module names.
3. 1–4 bullets per group: `Trước đây <cũ> → giờ <mới>` or `Thêm/Sửa <người dùng thấy gì> để <lợi ích>`.
4. **Ảnh hưởng** (only if real): 1–3 lines — what users notice + release risk.
5. **Then the same summary in English, directly below the Vietnamese block** under the heading `**Change summary (English)**` — this block is mandatory in every answer, even a one-line or noise-only summary, because non-Vietnamese readers rely on it alone: translate the one-sentence summary, every group and every bullet — no new facts, no omissions, natural technical English instead of word-for-word.

Sentences ≲25 words, everyday words, user/game as subject; unavoidable jargon explained once. Wording: endpoint/API → "màn hình … lấy dữ liệu từ máy chủ" · cache/Redis → "bộ nhớ tạm để chạy nhanh hơn" · race condition → "hai thao tác cùng lúc gây kết quả sai" · refactor → "dọn lại code cho gọn, cách chạy giữ nguyên" · migration → "đổi cấu trúc dữ liệu đang lưu" · null/NPE → "thiếu dữ liệu nên hệ thống báo lỗi".

Quality bar:
> **Hũ thưởng (Jackpot)**
> - Trước đây nổ hũ xong số tiền vẫn hiện số cũ vài giây → giờ về 0 ngay khi trả thưởng.
> - Thêm hũ nhỏ, người chơi thấy đủ 4 mức thưởng thay vì 3.

> **Change summary (English)**
> **Jackpot prize**
> - The jackpot amount used to show the old value for a few seconds after a win → it now resets to 0 as soon as the prize is paid.
> - Added a mini jackpot tier, players now see all 4 prize tiers instead of 3.

**Part 2 — English commit message**, fenced code block:

```
type(scope): imperative summary ≤72 chars

- key change
- key change
```

- type = dominant change: `feat` (new functionality) / `fix` / `refactor` / `perf` / `chore` / `docs` / `test` / `build`.
- scope = `TICKET` from the header; if `none` → short area name or omit.
- Mirror the tone/format of `STYLE` subjects.

## Don'ts

- Extra git/bash calls "to double-check" — the header is authoritative.
- `git diff main HEAD` (misses uncommitted work, pulls in main's newer commits).
- Reading FAN_OUT chunks in the main context, or launching subagents across several messages.
- Part 1 as a dev changelog (files, classes, internals); English block above or instead of the Vietnamese one, or skipped entirely; missing ticket scope; silent stale-base.
