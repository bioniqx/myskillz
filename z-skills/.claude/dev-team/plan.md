# Plan — z-brainstorming orchestrates every z-* sibling

## Understanding

Approved FAST design (z-brainstorming, DECISION pick=A auto=1, RESULT approve yes).
Today `_shared/handoff.py` routes only 7 siblings (`SKILLS` has 8 entries including
z-brainstorming); 5 installed skills are unreachable: z-find-skills, z-frontend-design,
z-awesome-gamedev, z-video-shotcraft, z-viral-video-studio. `call --to` is gated by
`RING` (7 members), so z-brainstorming cannot hand off to those 5 at all. Two disjoint
slices close the gap:

1. Routing core (`_shared/handoff.py` + tests + vendored refresh): add the 5 skills to
   `SKILLS`, `ROUTE_RULES` (domain patterns, ASCII-folded Vietnamese included),
   `BECAUSE`, `EXITS` (leaf exits reuse the existing event words design/implement/bug),
   and `RING` (7 -> 12; z-idea-to-spec stays outside per its existing rule). New
   z-brainstorming exits: game-dev, ui-design, find-skill, viral-video, product-video.
   Then `sh _shared/sync.sh` refreshes the 8 vendored `scripts/handoff.py` copies.
2. Orchestrator docs (`z-brainstorming/SKILL.md` + new `siblings.md`): the SKILL.md body
   is at 493/500 lines, so the full orchestration table (all 12 siblings: route trigger,
   call command, exit events) goes into `z-brainstorming/siblings.md`; SKILL.md gains at
   most 4 gated pointer lines (R9 read gate + R13 exits bullet). Frontmatter untouched -
   the description already advertises sibling routing.

Out of scope: no frontmatter changes, no sync.sh list changes (the 5 new skills keep no
vendored handoff.py - they do not run handoff themselves today), no SKILL.md rewrites of
R0-R14 semantics, no changes to check.py, no installer changes, no commit in slices.

Pinned vocabulary (both slices must match exactly): RING order appends
z-find-skills, z-frontend-design, z-awesome-gamedev, z-video-shotcraft, z-viral-video-studio.
z-brainstorming EXITS appends: game-dev -> z-awesome-gamedev, ui-design -> z-frontend-design,
find-skill -> z-find-skills, viral-video -> z-viral-video-studio, product-video -> z-video-shotcraft.
New-skill leaf EXITS use only existing event words: design -> z-brainstorming,
implement -> z-dev-team, bug -> z-systematic-debugging.

## Open questions

- Resolved: work lands on main (user directive); FAST pick auto-approved by `ask.py fast`.

## Assumptions

- Repo suite baseline recorded before start (full discover): Ran 1014 tests, FAILED
  (failures=2), both pre-existing and out of scope - never fixed by these slices:
  (1) test_install_dsh.test_inventory_prints_dest_and_counts, `assertEqual(len(SKILLS), 12)`
  failing 13 != 12 (installer inventory drift); (2) test_skill_references
  .test_every_skill_prose_file_names_only_existing_paths, ~25 z-awesome-gamedev sub-skill
  SKILL.md files referencing missing references/*.md paths.
- The dirty file `.video_agent/plugin_root` at the git root predates this task - never
  staged, never committed.
- z-brainstorming SKILL.md body must stay under 500 lines (skill-criteria hard target).

## Dispatch DAG

S1 (code, _shared/handoff.py + tests + 8 vendored copies) ∥ S2 (docs, z-brainstorming/SKILL.md + siblings.md).
No deps; disjoint footprints; 2 parallel lanes. Post-merge conductor steps (not slices):
re-run the full suite, then `sh install-zcode.sh` to refresh installed copies.

```json
{"request": "Extend z-brainstorming so it can invoke and orchestrate every z-* skill in z-skills: add z-find-skills, z-frontend-design, z-awesome-gamedev, z-video-shotcraft, z-viral-video-studio to _shared/handoff.py routing (SKILLS, ROUTE_RULES, BECAUSE, EXITS, RING), refresh vendored copies via sync.sh, and document the orchestration table in z-brainstorming/siblings.md with gated pointers from SKILL.md",
 "profile": "balanced",
 "glm": {"tier": "api"},
 "commands": {"build": "none",
              "test": "cd z-skills && PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s _shared/tests -t _shared/tests",
              "test_file": "none",
              "lint": "none",
              "lint_file": "none",
              "typecheck": "none",
              "typecheck_file": "none"},
 "contracts": [],
 "notes": "All paths git-root relative. English plain ASCII in every changed line (repo rule). z-brainstorming/SKILL.md body is at 493/500 lines: S2 adds at most 4 lines there and pushes all detail into siblings.md; never touch the SKILL.md frontmatter (description/when_to_use already cover sibling routing). S1 runs `sh _shared/sync.sh` inside the slice and commits the 8 refreshed vendored scripts/handoff.py copies (test_vendored.py hashes them byte-identical). Do not extend sync.sh lists. Event vocabulary is pinned in Understanding - S2 must copy it verbatim. Route rules follow fold_ascii semantics (Vietnamese diacritics stripped: 'thiet ke giao dien', 'lam game', 'ky nang'); do not add new skills to SUPPRESS_IF_FEATURE or FEATURE_BOUNCE. Never stage .video_agent/plugin_root.",
 "test_globs": [],
 "slices": [
  {"id": "S1", "title": "Route all 5 missing siblings in handoff.py",
   "goal": "z-brainstorming can route, call, and hand off to every installed z-* skill: the 5 missing skills become route targets with domain trigger patterns, reasons, exits, and RING membership; vendored copies refreshed",
   "kind": "code", "size": "large", "deps": [],
   "files": ["z-skills/_shared/handoff.py",
             "z-skills/_shared/tests/test_handoff.py",
             "z-skills/z-brainstorming/scripts/handoff.py",
             "z-skills/z-dev-team/scripts/handoff.py",
             "z-skills/z-doc-generator/scripts/handoff.py",
             "z-skills/z-git-diff-summary/scripts/handoff.py",
             "z-skills/z-idea-to-spec/scripts/handoff.py",
             "z-skills/z-requirements-code-audit/scripts/handoff.py",
             "z-skills/z-systematic-debugging/scripts/handoff.py",
             "z-skills/z-writing-plans/scripts/handoff.py"],
   "risk": "high", "isolation": false,
   "criteria": ["SKILLS contains all 13 z-* skill folder names of z-skills/ (8 existing + z-find-skills, z-frontend-design, z-awesome-gamedev, z-video-shotcraft, z-viral-video-studio)",
                "ROUTE_RULES gains one entry per new skill, inserted after the z-doc-generator entry and before z-git-diff-summary, with patterns that route: 'find a skill for image search' and 'install a skill for pdf' and 'them skill cho x' -> z-find-skills; 'make the ui look distinctive' and 'thiet ke giao dien' and 'visual design pass' -> z-frontend-design; 'make a platformer game' and 'lam game' and 'add a shader to the player' -> z-awesome-gamedev; 'create a product promo video' and 'remotion' -> z-video-shotcraft; 'plan a tiktok short' and 'viral video script' -> z-viral-video-studio",
                "feature-shaped requests without a domain word ('add dark mode') still stay in z-brainstorming; 'no bug' denial and strong-debug words behave unchanged (existing RouteTests pass untouched)",
                "BECAUSE gains one reason line per new skill; SUPPRESS_IF_FEATURE and FEATURE_BOUNCE unchanged",
                "EXITS gains the 5 z-brainstorming events (game-dev, ui-design, find-skill, viral-video, product-video) and leaf exits for each new skill using only design/implement/bug events per the pinned vocabulary",
                "RING grows to 12 members (appends the 5 new names); handoff.py call --self z-brainstorming --to <each new skill> prints HANDOFF with the FROM-LINE; z-idea-to-spec still cannot call (existing test passes)",
                "handoff.py next --self z-awesome-gamedev --event implement prints handoff z-dev-team; exits_line for each new skill lists its events",
                "MAX_CHAIN stays 3 and cycle refusal intact (existing cap tests pass)",
                "`sh _shared/sync.sh` run from z-skills/ inside the slice; test_vendored.py passes (8 copies byte-identical to _shared/handoff.py)",
                "full suite has ZERO new failures vs the recorded baseline: test_handoff.py, test_vendored.py and test_all_skills.py fully green, and only the 2 named pre-existing failures remain (test_install_dsh inventory 13!=12, test_skill_references z-awesome-gamedev prose paths)"],
   "edge_cases": ["Vietnamese diacritics folded (thiet ke giao dien, lam game, tim skill)",
                  "'add a skill for pdf' routes to z-find-skills even though FEATURE_RE matches 'add'",
                  "a game bug report ('game crashes with traceback') still routes to z-systematic-debugging (earlier rule wins)",
                  "request naming two domains picks the higher-priority rule deterministically"],
   "context": ["z-skills/AGENTS.md", "z-skills/docs/skill-criteria.md"],
   "verify": "cd z-skills && sh _shared/sync.sh && PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s _shared/tests -t _shared/tests"},
  {"id": "S2", "title": "Orchestration table for all 12 siblings",
   "goal": "A single gated reference (siblings.md) tells z-brainstorming how to route, call, and exit to every sibling; SKILL.md gains at most 4 pointer lines and stays under 500 body lines",
   "kind": "docs", "size": "small", "deps": [],
   "files": ["z-skills/z-brainstorming/SKILL.md",
             "z-skills/z-brainstorming/siblings.md"],
   "risk": "low", "isolation": false,
   "criteria": ["siblings.md has one row per sibling of z-brainstorming (all 12): route trigger words, the exact handoff.py command (route stays automatic; call --self z-brainstorming --to <skill>; next --self z-brainstorming --event <event>), and its exit events",
                "siblings.md documents the 5 new z-brainstorming exit events verbatim: game-dev, ui-design, find-skill, viral-video, product-video, matching S1's EXITS",
                "siblings.md states the standing guards: at most 3 skills per task, cycle refusal, never pick a sibling from memory - run handoff.py, subagents never invoke skills",
                "SKILL.md adds at most 4 lines: one R9 load gate ('siblings.md when routing to or borrowing from a sibling') and one R13 bullet naming the new exit events pointing at siblings.md",
                "SKILL.md body stays under 500 lines; frontmatter (description, when_to_use, allowed-tools, metadata) byte-identical to before",
                "plain English ASCII everywhere; no emoji, no decorative Unicode",
                "hygiene suite green: PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s _shared/tests -t _shared/tests -p test_all_skills.py"],
   "edge_cases": ["SKILL.md near the 500-line ceiling - overflow goes to siblings.md, never by trimming R0-R14 semantics",
                  "siblings.md is loaded only when routing or borrowing (progressive disclosure), never unconditionally",
                  "test_skill_references checks every prose file's referenced paths: siblings.md must name only paths that exist in the repo, and SKILL.md may reference siblings.md only because the same slice creates it - the test stays at its baseline offender count"],
   "context": ["z-skills/z-brainstorming/SKILL.md", "z-skills/docs/skill-criteria.md"],
   "verify": "cd z-skills && PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s _shared/tests -t _shared/tests -p test_all_skills.py && sed -n '24,$p' z-brainstorming/SKILL.md | wc -l"}
 ]}
```
