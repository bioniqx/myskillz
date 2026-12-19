# Skill lanes - any z-* skill, several at once

z-brainstorming reaches every `z-*` skill in the folder it is installed in:
the hand-off siblings in `siblings.md` and every lens skill in the purpose
families - `z-ui-*` (visual styles, design systems, motion, GSAP, review and
repair), `z-game-design-*`, `z-game-dev-*`, `z-psychology-*`, `z-vercel-*` -
plus the standalone writing, docs, teaching and language skills.
`scripts/skills.py` is the binding copy for choosing and calling them: run
it, never pick a skill from memory.

Load gate (R9): read this file when the request names another skill, or the
task touches a domain a sibling owns (a style, a framework, a platform). A
plain hand-off needs no skill lane: that is `siblings.md`.

## Contents

What a call is - Commands - Choose - Combine - Run the calls - Merge - Example

## What a call is

A skill call reads that skill's `SKILL.md` and applies it to one slice of
the task. It never goes through the harness skill tool and never runs the
skill's own procedure: no `open`, no mode, no approval step, no hand-off.
That is why it works on ZCode and on dsh, and inside a subagent.

Two kinds, printed on every `CANDIDATE` line and every block:

- `lens` - a skill whose body is rules to apply (a design style, a
  guideline, a component set, a checklist). It runs in a skill lane.
- `engine` - one of the 13 sibling skills in `handoff.SKILLS` that owns a
  procedure and state files (`z-writing-plans`, `z-dev-team`,
  `z-systematic-debugging`, ...). It never runs in a lane: `call` prints
  the `handoff.py call` line instead, and the 3-skill chain cap stands.

`invoke=user` marks a skill with `disable-model-invocation: true`. `call`
runs it only when the request itself names it; otherwise it prints `SKIP`.

## Commands

`S` is `<skill_dir>/scripts/skills.py`. Stdin is the user request, verbatim:
`call` reads the pace from it. Function words are dropped on the request
side, and a compound name is reached from its split parts (`neo brutalism`,
`neo-brutalism`). A request whose words have no English twin in the
frontmatter may add one line `KEYWORDS: <English terms>`. Both commands
exit 0, except a usage error (exit 2).

```bash
# 1. shortlist: candidates with score, kind and the tokens that matched;
#    COMBO is the suggested 1-3 skill call on distinct parts of the request
python3 "$S" pick --max 6 <<'EOF'
<the user request>
EOF

# 2. call: one block per skill, waves at the lane cap
python3 "$S" call --to z-ui-neobrutalism,z-ui-web-guidelines <<'EOF'
<the user request>
EOF
```

`--cap N` widens one wave past the lane cap, only when the user asks for
it. `--root DIR` points at another skills folder.

## Choose

1. Call skills only where their rules change the design or the build: the
   user named one, the path is Architectural and a sibling owns part of it,
   or the request names a style or framework that has a skill.
2. Take them from `COMBO` or `CANDIDATE`, or name any skill the catalog
   printed. `call` takes `z-name`, the short `name`, or `/z-name`/`$z-name`
   and resolves it to the catalog name. One that is not there fails with
   `NEAR:` suggestions.
3. One skill per distinct question. Two skills on one question are a second
   copy of one lane (R8). Default 1-3 skills; the rest wait for the next
   wave.
4. An `engine` skill is not a lane. When the next step is its job, that is
   the R1 hand-off (`siblings.md`), not `call`.

## Combine

Several skills can answer one request, each on its own question. Run `pick`
once on the request. Its `COMBO:` line names up to three skills whose matched
tokens cover different parts of the request, preferring specific tokens over
generic words (`page`, `menu`, `style`); the first is the leader. Check each
named skill's `why` and the `CANDIDATE` lines, drop a repeat question or a
wrong fit, add one the request names, then run `call --to a,b,c` once with
the same request on stdin. A combo of one is valid when one skill covers the
request. Never put two skills on the same question (R8), and never load
several skill bodies on the main thread: each LENS block gets its own lane,
context path or Read (Run the calls).

The folder is grouped into purpose families. Each family layers like this:

- UI and motion (`z-ui-*`): Discovery `z-ui-research`, `z-ui-prototype`,
  `z-ui-ask-emil` (the router). Build `z-ui-animate`, `z-ui-choreograph`,
  `z-ui-gestures`, `z-ui-animate-expo`, `z-ui-ask-sonner`,
  `z-ui-pick-library`, `z-ui-mobile-native`; GSAP `z-ui-gsap-core`,
  `z-ui-gsap-timeline`, `z-ui-gsap-scrolltrigger`, `z-ui-gsap-plugins`,
  `z-ui-gsap-utils`, `z-ui-gsap-react`, `z-ui-gsap-frameworks`,
  `z-ui-gsap-performance`. Review and repair `z-ui-review-animations`,
  `z-ui-improve-animations`, `z-ui-find-animation-opportunities`,
  `z-ui-remove-animations`, `z-ui-animation-performance`, `z-ui-interrupt`,
  `z-ui-fix-layout-shift`, `z-ui-break-test`. References
  `z-ui-emil-design-eng`, `z-ui-apple-design`, `z-ui-animation-vocabulary`.
  Visual styles and design systems are one skill each (`z-ui-brutalism`,
  `z-ui-shadcn`, `z-ui-material`, `z-ui-apple-design`, ...).
- Game design (`z-game-design-*`): design audits, extractors, builders and
  lenses (attribution, Bartle, Fogg, flow, FTUE, leaderboard, peak-end,
  player motivation, ...), plus `z-game-design-red-team-audit` and
  `z-game-design-emotional-moodboard`.
- Game dev (`z-game-dev-*`): `z-game-dev-router` (engine), first steps,
  team gap, budget and time estimators.
- Psychology (`z-psychology-*`): `z-psychology-toolkit` (entry router),
  `z-psychology-research`, `z-psychology-customer-profiler`,
  `z-psychology-team-conflict-patterns`.
- Web platform (`z-vercel-*`): deploy, CLI, React composition, view
  transitions, best practices, React Native, cost optimization.
- Standalone: `z-write-swift`, `z-lang-tutor`, `z-teach`; the core workflow
  skills stay hand-offs in `siblings.md`.

`z-ui-ask-emil`, `z-ui-learn-taste`, `z-ui-pick-library`, `z-ui-prototype` and
`z-ui-review-animations` are `invoke=user`: `call` runs one only when the
request itself names it (`$z-ui-review-animations`). An engine skill is a
hand-off, not a lens: run it before or after the lens set, not as a lane.

## Run the calls

- **SLOW or PACE full** - skill lanes. One `Agent` call per LENS block in
  ONE message, `subagent_type: "z-skill-lane"`, the prompt is the block's
  `PROMPT` with the brackets filled, plus the WATCH sleep. Agent not
  installed: `Explore`, with `agents/z-skill-lane.md` read once and pasted
  ahead of the prompt. Skill lanes share the R7 lane cap.
- **PACE fast** - no lane. Name each `PATH` in the `context` of the
  `dev-team/plan.md` slice that needs it, so the programmer lane reads the
  skill with its files. Several skills on one slice are several `context`
  entries.
- **PACE direct or PACE short** - no lane. `Read` every `PATH` in ONE
  message, then apply them one after the other to the edit.

A harness with no Agent tool takes the PACE short row at every pace. The
NEXT line names the pace it read from the request; when the request was not
on stdin it says the pace is unknown, so pass the request.

## Merge

A brief is a lens on the design, not a fact ledger. Before a rule enters a
draft:

```bash
python3 <skill_dir>/scripts/check.py cites --root <the ROOT line of that block> <<'EOF'
<the FINDINGS lines, verbatim>
EOF
```

A `BAD` or `DROP` line is dropped or re-read. A line with two cites comes
back `NOQUOTE`, unchecked, so the agent file keeps one rule per line. A rule
that changes the design is cited in the spec as `<skill>/<file>:<line>`
(SKILL.md or a reference file it names), and Assumptions gains one line
`applied skill: <name>`. A `CONFLICTS` line between two skills is settled by
one direct Read of both cited lines: the user's request wins, then the more
specific skill. `UNKNOWN` lines become assumptions (R6).

## Example

Request: "Thiet ke landing page cho quan ca phe, phong cach
neo-brutalism, dung shadcn."

1. `pick` ranks `z-ui-neobrutalism` and `z-ui-shadcn` first (`why=name:...`) and
   prints `COMBO: z-ui-neobrutalism,z-ui-shadcn,z-ui-design-taste`;
   `z-ui-ux-pro-max` shows `kind=engine`.
2. `call --to z-ui-neobrutalism,z-ui-shadcn,z-ui-design-taste` prints three
   LENS blocks, then `WAVE 1: z-ui-neobrutalism z-ui-shadcn` and
   `WAVE 2: z-ui-design-taste` on FAST (cap 2).
3. Wave 1 goes out as two `z-skill-lane` calls in ONE message: the visual
   rules, and the component set. The third launches when a slot frees.
4. `check.py cites --root ~/.zcode/skills` on the returned FINDINGS; the
   design cites the rules it kept.

Combine example: "xay command menu co animation bang GSAP trong React".

1. `pick` ranks `z-ui-gsap-react` first (`why=name:gsap name:react
   description:animation`) and prints its combo.
2. When the build also needs them, keep up to three on different questions:
   `z-ui-gsap-react` (framework wiring), `z-ui-animate` (one motion decision),
   `z-ui-choreograph` (the list entrance); drop any whose `why` only repeats
   a token already covered.
3. `call --to z-ui-gsap-react,z-ui-animate,z-ui-choreograph` prints three LENS
   blocks in the cap's waves; under PACE fast one plan slice lists all
   three `PATH`s in its `context`.
