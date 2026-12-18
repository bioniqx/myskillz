# Skill lanes - any z-* skill, several at once

z-brainstorming reaches every `z-*` skill installed next to it: the 13
hand-off siblings in `siblings.md` and every style, framework, motion and
guideline skill in the same folder. `scripts/skills.py` is the binding copy
for choosing and calling them: run it, never pick a skill from memory.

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
# 1. shortlist: candidates with score, kind and the tokens that matched
python3 "$S" pick --max 6 <<'EOF'
<the user request>
EOF

# 2. call: one block per skill, waves at the lane cap
python3 "$S" call --to z-neobrutalism,z-web-design-guidelines <<'EOF'
<the user request>
EOF
```

`--cap N` widens one wave past the lane cap, only when the user asks for
it. `--root DIR` points at another skills folder.

## Choose

1. Call skills only where their rules change the design or the build: the
   user named one, the path is Architectural and a sibling owns part of it,
   or the request names a style or framework that has a skill.
2. Take them from `CANDIDATE`, or name any skill the catalog printed. `call`
   takes `z-name`, the short `name`, or `/z-name`/`$z-name` and resolves it
   to the catalog name. One that is not there fails with `NEAR:` suggestions.
3. One skill per distinct question. Two skills on one question are a second
   copy of one lane (R8). Default 1-3 skills; the rest wait for the next
   wave.
4. An `engine` skill is not a lane. When the next step is its job, that is
   the R1 hand-off (`siblings.md`), not `call`.

## Combine

Several skills can answer one request, each on its own question. Run `pick`
once on the request, keep 1-3 candidates whose `why` matches a different
part of it, then `call --to a,b,c` once with the same request on stdin.
Never put two skills on the same question (R8), and never load several
skill bodies on the main thread: each LENS block gets its own lane, context
path or Read (Run the calls).

The folder's UI and motion family layers like this:

- Discovery: `z-ui-research`, `z-prototype`, `z-ask-emil` (the router).
- Build: `z-animate`, `z-choreograph`, `z-gestures`, `z-animate-expo`,
  `z-ask-sonner`, `z-pick-ui-library`, `z-mobile-native`; GSAP:
  `z-gsap-core`, `z-gsap-timeline`, `z-gsap-scrolltrigger`, `z-gsap-plugins`,
  `z-gsap-utils`, `z-gsap-react`, `z-gsap-frameworks`, `z-gsap-performance`.
- Review and repair: `z-review-animations`, `z-improve-animations`,
  `z-find-animation-opportunities`, `z-remove-animations`,
  `z-animation-performance`, `z-interrupt-ui`, `z-fix-layout-shift`,
  `z-break-ui`.
- References and standalone: `z-emil-design-eng`, `z-apple-design`,
  `z-animation-vocabulary`, `z-write-swift`.

`z-ask-emil`, `z-learn-taste`, `z-pick-ui-library`, `z-prototype` and
`z-review-animations` are `invoke=user`: `call` runs one only when the
request itself names it (`$z-review-animations`). An engine skill is a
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

1. `pick` ranks `z-neobrutalism` and `z-shadcn` first (`why=name:...`), then
   `z-web-design-guidelines`; `z-ui-ux-pro-max` shows `kind=engine`.
2. `call --to z-neobrutalism,z-shadcn,z-web-design-guidelines` prints three
   LENS blocks, then `WAVE 1: z-neobrutalism z-shadcn` and
   `WAVE 2: z-web-design-guidelines` on FAST (cap 2).
3. Wave 1 goes out as two `z-skill-lane` calls in ONE message: the visual
   rules, and the component set. The third launches when a slot frees.
4. `check.py cites --root ~/.zcode/skills` on the returned FINDINGS; the
   design cites the rules it kept.

Combine example: "xay command menu co animation bang GSAP trong React".

1. `pick` ranks `z-gsap-react`, `z-animate`, `z-choreograph`, `z-gsap-core`.
2. Keep three on different questions: `z-gsap-react` (framework wiring),
   `z-animate` (one motion decision), `z-choreograph` (the list entrance).
3. `call --to z-gsap-react,z-animate,z-choreograph` prints three LENS
   blocks in the cap's waves; under PACE fast one plan slice lists all
   three `PATH`s in its `context`.
