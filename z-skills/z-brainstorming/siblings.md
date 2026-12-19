# Sibling orchestration table - z-brainstorming

One row per sibling of z-brainstorming: what routes there, the exit event
that hands the next job over, and the exact `handoff.py` commands. The
routing decision itself is never made from this file or from memory:
round-1 `open` routes automatically and its line is binding.

Load gate (R9): read this file only when routing to or borrowing from a
sibling. Never load it unconditionally.

## Standing guards

- At most 3 skills per task; `handoff.py` enforces the cap and refuses a
  cycle.
- Never pick a sibling from memory - run `handoff.py` and follow its
  `NEXT:` line.
- Subagents never run `handoff.py`; only a skill lane reads a skill, and
  only the one its prompt names (`skill-lanes.md`).
- A mixed request hands off the first step only; routing is not
  implementation, so R0 still stands.

## Commands

`H` is the `handoff.py` path found by the discovery line in SKILL.md
(Mode section). Route stays automatic: round-1 `open` already ran it, and
`ROUTE` other than `none` is binding - do not run `route` again (R14).

- Mid-task hand-off, when the next step is the sibling's job:
  `python3 "$H" call --self z-brainstorming --to <skill>`
- R13 exit, only when the user wants that next job:
  `python3 "$H" next --self z-brainstorming --event <event>`
- Borrow a sibling agent as a lane (R11):
  `python3 "$H" borrow --self z-brainstorming --agent <name>`

Route trigger words below follow the router's fold_ascii matching
(Vietnamese diacritics stripped), so `thiet ke giao dien` matches a
diacritics-full request. They are recognition aids; the script decides.

## The 13 siblings

Every other skill in the folder (the `z-ui-*`, `z-game-design-*`,
`z-game-dev-*`, `z-psychology-*`, `z-vercel-*` and standalone lens families)
is a lens, not a sibling: call it through `skill-lanes.md`.

| Sibling | Route trigger words (fold_ascii) | Exit event from z-brainstorming | Commands |
| --- | --- | --- | --- |
| z-idea-to-spec | is it viable, business model, make money, product idea, y tuong san pham | none - route only at round-1 open | `python3 "$H" call --self z-brainstorming --to z-idea-to-spec` |
| z-systematic-debugging | traceback, stack trace, failing test, flaky, regression, bug, bi loi | none - route only | `python3 "$H" call --self z-brainstorming --to z-systematic-debugging` |
| z-requirements-code-audit | match the spec, requirements traceability, gaps between spec, doi chieu spec | none - route only | `python3 "$H" call --self z-brainstorming --to z-requirements-code-audit` |
| z-doc-generator | write the readme, api reference, user guide, document this repo, write docs | none - route only | `python3 "$H" call --self z-brainstorming --to z-doc-generator` |
| z-git-diff-summary | commit message, pr message, what did this branch, summarize the branch, tom tat thay doi, so sanh voi main | `commit-message` | `python3 "$H" call --self z-brainstorming --to z-git-diff-summary` ; `python3 "$H" next --self z-brainstorming --event commit-message` |
| z-writing-plans | write the plan, approved design, thiet ke da duyet, viet plan | `architectural-approved` | `python3 "$H" call --self z-brainstorming --to z-writing-plans` ; `python3 "$H" next --self z-brainstorming --event architectural-approved` |
| z-dev-team | implement the plan, plan is approved, just implement | `bounded-large` | `python3 "$H" call --self z-brainstorming --to z-dev-team` ; `python3 "$H" next --self z-brainstorming --event bounded-large` |
| z-find-skills | find a skill, is there a skill that can, install a skill, how do I do X, ky nang | `find-skill` | `python3 "$H" call --self z-brainstorming --to z-find-skills` ; `python3 "$H" next --self z-brainstorming --event find-skill` |
| z-ui-frontend-design | ui design, frontend design, visual design, thiet ke giao dien | `ui-design` | `python3 "$H" call --self z-brainstorming --to z-ui-frontend-design` ; `python3 "$H" next --self z-brainstorming --event ui-design` |
| z-ui-ux-pro-max | design system, he thong thiet ke, ux audit, ux guidelines, ui ux, typography, font pairing, color palette, responsive layout, accessibility | `ui-ux` | `python3 "$H" call --self z-brainstorming --to z-ui-ux-pro-max` ; `python3 "$H" next --self z-brainstorming --event ui-ux` |
| z-game-dev-router | game, make a game, game dev, player, level, enemy, shader, lam game | `game-dev` | `python3 "$H" call --self z-brainstorming --to z-game-dev-router` ; `python3 "$H" next --self z-brainstorming --event game-dev` |
| z-video-shotcraft | product video, product promo, promo video, turn the page into a video | `product-video` | `python3 "$H" call --self z-brainstorming --to z-video-shotcraft` ; `python3 "$H" next --self z-brainstorming --event product-video` |
| z-viral-video-studio | viral video, tiktok, youtube shorts, video script, thumbnail, $viral-video-studio | `viral-video` | `python3 "$H" call --self z-brainstorming --to z-viral-video-studio` ; `python3 "$H" next --self z-brainstorming --event viral-video` |

An exit event fires only under R13: the design was approved, the user
wants that next job, and the event comes from the `EXITS` line - announce
it in one line, then follow the printed `NEXT:`. When the job shows up
mid-task instead, use the `call` form. Both count toward the 3-skill cap.
