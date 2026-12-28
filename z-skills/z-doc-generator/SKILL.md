---
name: z-doc-generator
description: >-
  Generate accurate Markdown documentation for an existing codebase: one recon
  scan, then up to 3 parallel writer subagents, then targeted review. Use when
  the user wants to document a project, write or update a README, API reference,
  architecture overview, setup/onboarding guide, user guide, data model, testing
  or deployment doc, handover documentation, or says "document this repo",
  "write docs for my code", "explain this codebase in markdown", "generate
  project documentation", or "the docs are out of date". Trigger for any request
  to produce Markdown docs derived from source code.
metadata:
  models: glm-5.3-flash | deepseek-flash | glm-5.3 | glm-5.4 | deepseek-v4-pro | claude-sonnet-5.5
  harness: zcode | dsh
---

# Doc Generator — capped parallel pipeline

Codebase in, correct Markdown docs out, in **≤ 4 main-thread turns**. This file is
self-contained: every brief, template and script you need is below. **Never read any
other file of this skill.** `agents/` are installer assets. `scripts/handoff.py` is
run, not read.

**Sibling handoff is Turn 1.** One call. The working directory stays the repo. `<base dir>` is the "Base directory for this skill" line. The heredoc is the user request. Empty stdin does not route.

```bash
H=; for d in "<base dir>" ~/.zcode/skills/z-doc-generator .zcode/skills/z-doc-generator .agents/skills/z-doc-generator ~/.agents/skills/z-doc-generator; do [ -f "$d/scripts/handoff.py" ] && H=$d/scripts/handoff.py && break; done; [ -n "$H" ] || { echo "z-doc-generator: handoff.py not found"; exit 1; }
python3 "$H" open --self z-doc-generator <<'EOF'
<user request. A FROM-LINE stays first.>
EOF
```

`OPEN: routed` means follow `NEXT:` and do not recon. `OPEN: stay` means the prelude is the recon. `GUARD` lines bind the whole task. After the summary, `next --event commit-message` or `code-wrong` only when the user wants that job. When a later step is a job this skill does not do, run `handoff.py call --self z-doc-generator --to <skill>` and follow `NEXT:`. When a lane needs another skill's agent, run `handoff.py agents`, then `handoff.py borrow --self z-doc-generator --agent <name>`. `AGENT` is one Agent call with that `subagent_type` and the printed `PROMPT`, and no `model` parameter. `HANDOFF` means follow `NEXT:` and do not dispatch that agent. Subagents do not load skills and do not borrow.

---

## 0. EXECUTION CONTRACT — obey literally, do not re-derive

| # | Rule | Violation = bug |
|---|------|-----------------|
| R0 | If the prelude printed `PACE: direct`, that `NEXT` line is the whole run. You write the one named doc yourself. No writer, no reviewer, no Gate. A general "document this repo" is `PACE: full`. When the prelude prints `PACE: slow`, follow that `NEXT`. Under SLOW nobody is asked: quality first, the best approach is chosen and carried out without approval, the change is reviewed and fixed until a review is clean, and `handoff.py slow-done` commits the paths this task changed; the summary table stays in the chat. Under SLOW the Gate (section 3.0) is skipped because nobody answers it: use the star set of section 3.1 or the set the user already named, say so in one line, and launch the writers without waiting for a reply. | Launching an agent for one named doc |
| R1 | **Turn budget ≤ 4 without a Gate, ≤ 5 with one** (cache hit: ≤ 2). Turn = one main-thread message. The Gate question (§3.0) belongs to Turn 2 and the answer starts Turn 3; only the two §5 exceptions may add a turn. `PACE: direct` ignores this table. Under SLOW there is no turn budget. | Adding a turn a batch could absorb |
| R2 | **One message = all independent calls.** 1 bash + up to the R3 cap of Tasks go in ONE message. | Sending calls one at a time |
| R3 | **Wave cap = the LANES line from open (2 on FAST, 3 on SLOW).** More docs → consecutive waves of that cap, biggest doc first. Writers start only after the set is known. Reviewers and one retry stay inside the same cap. The launch message also starts the WATCH sleep open printed. On LANE-WATCH follow that line: do not stop a writer that has started, and do not launch the next wave until a writer returns or is stopped. | More agents than the cap, or waiting with no WATCH |
| R4 | **One bash call per phase.** Chain with `;` `&&` `2>/dev/null`. | Two bash calls in one phase |
| R5 | **Zero cold-start reads for subagents.** Inline the facts + brief + file list into every Task prompt. Its first tool call hits target code, never a brief or manifest file. | Subagent reading this skill or the manifest |
| R6 | **No narration.** No "Let me…", no phase summaries, no pasting doc bodies into the main thread. Docs live on disk. The doc table (§0.1) is the one exception. | Any prose between tool calls |
| R7 | **Reasoning effort: main thread `high`, writers `max`, reviewers `max`.** The two agent files pin `thoughtLevel: max`; say the same effort in every Task prompt. | An effort in a Task prompt that contradicts the agent file |
| R8 | **Never redo work.** Diff-skip via `<state dir>/state.json` before every wave. | Rewriting an unchanged doc |
| R9 | **Subagent returns ≤ 5 lines.** Never the doc body. | Long subagent returns |
| R10 | **Failure budget: 1 retry per doc, bundled into the next wave (still within the R3 cap).** Never a dedicated retry turn, never a third attempt. On the second miss, check that doc with the finish bash on the main thread. | Retry loops |

On ZCode, R2's Tasks are `Agent` tool calls with `subagent_type: "z-doc-writer"`/`"z-doc-reviewer"`,
`run_in_background: true`, and no `model` parameter. The agent file has no model id, so the
lane uses the session model. Fire all of them in ONE message, one per doc, plus the WATCH sleep, then end the turn.

### 0.1 Progress table (the one allowed narration)

Show the doc table in the Turn 2 message (chosen rows `chờ`, cached rows
`cached`), again in any retry-wave message, and at the top of the Turn 4
summary — one row per selected doc:

| Doc | Trạng thái |
| --- | --- |
| overview.md | xong |
| api-reference.md | đang review |
| setup-guide.md | cached |

Statuses: `xong`, `đang chạy`, `đang review`, `chờ`, `cached`, `retry 1`, `thất bại` (quote the error after it).

`<state dir>` is `$DOCGEN_STATE_DIR` when that variable is set, else `.zcode/doc-gen` (the scripts below read it as `S` with `${DOCGEN_STATE_DIR:-.zcode/doc-gen}`). The first line of `<state dir>/recon.md` is `HEAD: <hash>`; the manifest never repeats it.

**Turn ledger (target):**

| Turn | Content (single message) |
|------|--------------------------|
| 1 | 1 call: `handoff.py open` (route + cache check + recon + fact pack) |
| 2 | Gate list (section 3.0) only; it ends the turn. Gate skipped: this is the write wave (1 line of intent + 1 bash + up to the R3 cap of writers) |
| 3 | Gate skipped: the review wave (section 4). Gate ran: the write wave of section 3.3 (1 bash + up to the R3 cap of writers) |
| 4 | 1 bash (mechanical verify + update state) + final summary. Gate ran: the review wave is Turn 4 and finish is Turn 5 |

Skip the review wave unless a doc written this run is `api-reference.md`, `data-model.md` or `configuration.md` (section 4). A cache hit is known only after the Turn 1 call: Turn 2 then reports the `[cached]` list and stops (decision table).

---

## 1. DECISION TABLE — pick a row, act, do not deliberate

| Situation | Play |
|---|---|
| Cache hit (`HEAD` unchanged) + all scopes unchanged | Report `[cached]` list, ask nothing, stop at Turn 2 |
| User named specific docs | Use exactly those. Confirm in one clause inside Turn 2 |
| User said nothing specific | Run the Gate (§3.0): adapted numbered list with `[create]`/`[update]` tags, a bare "ok" selects the ★ set. Do not launch writers until the reply |
| Non-interactive run (nobody to answer), or `PACE: slow` | Use the ★ set (§3.1), state it in one line, skip the Gate |
| > the R3 cap of docs selected | Waves of that cap, longest/HIGH first |
| Repo > 3000 files or monorepo | Turn 1 becomes: 1 bash (root recon) + up to the R3 cap of read-only shards, one per package — same message. Shards run as `Explore`, a ZCode built-in. Ask which packages to document inside the Gate message; under SLOW nobody is asked: document the packages the user already named, else every package |
| No git repo | Recon script auto-falls back to a mtime hash; everything else identical |
| Requirements/spec docs found | Read-only sources. **Never** write into them. Rename any colliding output |
| Subagents unavailable in this harness | §6 sequential fallback |
| Subagent fails/returns junk | Retry once in the next wave's message. Fails twice → report the gap, never ship silently |

---

## 2. TURN 1 — RECON (exactly one call, nothing else)

`open` already ran `scripts/recon.sh` from the repo root. It checks cache, builds the manifest AND the fact
pack in one pass, and degrades gracefully with no git / no ripgrep. Do not run that script yourself, and do not read it.

**Then, in your own head only** (no extra tool call), compress the prelude into this manifest.
You will paste slices of it into Task prompts; it is written to `<state dir>/recon.md` in Turn 2, before any writer starts.

```
# Recon: <project>
Stack: <langs, frameworks>     Files: <n>
Purpose: <1-2 lines>
Commands: install=<...> build=<...> run=<...> test=<...> lint=<...>
Read-only specs (NEVER write): <paths>
Output dir: <docs/ or docs/generated/>
Entry points: <file:line …>
Dirs: <dir> — <role>   (≤ 12 lines)
API surface: <METHOD /path or Symbol()> — <file:line>   (≤ 25 lines)
Data models: <Name> — <file:line>                       (≤ 15 lines)
Config/env: <VAR> — <where>                             (≤ 12 lines)
Existing docs: <path> — current|stale|missing
```

Rules: signatures over bodies — never read a full source file on the main thread. Manifest ≤ 150
lines; for huge repos keep per-doc slices only. **Output dir** = `docs/generated/` if user spec
docs already live in `docs/`, else `docs/`.

---

## 3. TURN 2 — GATE + WRITE WAVE (one message: Gate list or 1 line of intent + 1 bash + ≤ the R3 cap of Tasks)

### 3.0 Gate — select the docs (Turn 2)

Skip the Gate only when the user already named the docs (map each to its title and file, confirm in one clause) or the run is non-interactive (use the ★ set, say so in one line). Under SLOW the Gate is always skipped, because nobody answers it: use the docs the user already named, else the star set of section 3.1, say so in one line, and launch the writers without waiting for a reply. Otherwise:

1. Adapt §3.1 to this repo from the manifest, with no new reading: drop rows whose condition fails, dedupe against EXISTING DOCS, and tag each row `[create]` (the doc does not exist yet) or `[update]` (it exists).
2. Send ONE tight numbered list, ★ rows first and marked. A bare "ok" selects the ★ set, numbers select those rows, and the user may also name a language (default English). In a monorepo add the question "which packages should be documented?" to the same message.

```
★ rows are the default. Reply "ok", or the numbers you want (for example "1,3,6").
 ★1. [create] Project overview (overview.md) — covers: <scope>
 ★2. [create] Setup & run (setup-guide.md) — covers: <scope>
  3. [update] Configuration (configuration.md) — covers: <scope>
```

3. Do not launch writers in the Gate message. Speculation spends a full agent wave on docs the user may drop. End the turn after the list. On the reply, run the bash call of §3.3 for the chosen set and launch only those writers, at most the R3 cap. Never speculate reviews.

### 3.1 Catalog — include a row only when its condition holds

| ★ | Doc | File | Audience | Tier | Include when |
|---|-----|------|----------|------|--------------|
| ★ | Project overview | `overview.md` | mixed | HIGH | always |
| ★ | Setup & run | `setup-guide.md` | dev | HIGH | always |
| ★ | Architecture | `architecture.md` | dev | HIGH | ≥ 2 modules/services |
| ★ | API reference | `api-reference.md` | dev | HIGH | FACTPACK has routes/handlers/public SDK symbols |
| ★ | Data model | `data-model.md` | dev | HIGH | models/entities/CREATE TABLE found |
| ★ | User guide | `user-guide.md` | non-tech | LOW | app has a UI/CLI end users touch |
| ★ | Test plan & cases | `test-plan.md` | QA | HIGH | test dirs or requirement docs found |
| ★ | Installation & deployment | `deployment.md` | ops | HIGH | Dockerfile/compose/CI/IaC found |
| | Configuration | `configuration.md` | dev/ops | HIGH | ≥ 5 env vars or a config schema |
| | Contributing | `contributing.md` | dev | HIGH | user asks, or repo is open source |
| | Feature / functional spec | `feature-spec.md` | BA/PO | HIGH | requirement docs describe per-feature behaviour |
| | Requirements traceability | `traceability.md` | BA/PO | HIGH | requirement docs exist and map to code or endpoints |
| | Technical overview | `technical-overview.md` | PM/leader | LOW | user asks for a status or roadmap-level summary |
| | Admin guide | `admin-guide.md` | ops | HIGH | admin or config endpoints found |
| | Handover / ops | `handover.md` | mixed | HIGH | user says handover/onboarding/takeover |
| | Dependency & licence inventory | `dependencies.md` | mixed | LOW | user asks, or lockfiles are extensive |
| | QA checklist & bug-report flow | `qa-checklist.md` | QA | LOW | user asks |
| | FAQ / glossary | `faq.md` | non-tech | LOW | user asks |

Default run = the ★ rows whose condition holds (typically 4–6 docs → one wave).

`<output dir>/README.md` is reserved for this index: it is written by the §3.3 bash call, no catalog row and no writer uses it, and the project overview is `overview.md`. A repo-root README refresh is a separate `[update]` row whose target is the repo's own `README.md` (give the repo-root path directly, never a guessed `../README.md`); propose it only when the repo already has a README worth updating.

Docs that need business context beyond the code (roadmap, rationale, parts of BA intent) can only be drafted structurally: propose them and tell the user business-specific content needs their input.

### 3.2 Diff-skip (apply before launching anything)

For each selected doc with an entry in `state.json`: when `HEAD` is unchanged and
the doc file exists → mark `[cached]`, launch no writer and no reviewer. No script
prints a changed-file list, so a changed `HEAD` makes every scope changed;
`state.json` serves the full cache hit only (R8).

### 3.3 The one message

Send together, in this order, in a **single message**:

1. **The Gate list (§3.0) or, when the Gate was skipped, one line of intent** — e.g. `Writing 5 docs to docs/: overview, setup-guide, architecture, api-reference, user-guide (say "stop" to change the set).` Do not wait for a reply to the intent line; the Gate list ends the turn. Under SLOW there is no Gate list: the intent line names the set you picked under section 3.0, and the writers go out in that same message.
2. **One bash call** — writes the manifest and the state scaffold, creates the output dir and the index, deterministically, with no subagent. `[cached]` docs keep their previous `scope` and `head` in `state.json`. If the Gate answer changes the set, Turn 3 runs this call again with the final list:

```bash
S="${DOCGEN_STATE_DIR:-.zcode/doc-gen}"; D=<output dir>; mkdir -p "$D" "$S"
{ printf 'HEAD: %s\n' "<HEAD>"; cat <<'EOF'
<the manifest from §2, without a HEAD line>
EOF
} > "$S/recon.md"
cat > "$S/state.json" <<'EOF'
{"head":"<HEAD>","docs":{"<file>":{"scope":["<paths>"],"tier":"<HIGH|LOW>","head":"<HEAD>"}}}
EOF
{ echo "# Documentation"; echo; echo "_Generated $(date +%Y-%m-%d) from commit <HEAD>._"; echo; echo "## Technical"; for f in <HIGH files>; do echo "- [<title>](./$f)"; done; echo; echo "## Non-technical"; for f in <LOW files>; do echo "- [<title>](./$f)"; done; } > "$D/README.md"
```
   `$D/README.md` belongs to this index alone: no writer writes it and it links the overview (`overview.md`).
3. **At most the R3 cap of writer Tasks**, subagent type `z-doc-writer` (the installed ZCode agent, Appendix A; the built-in `general-purpose` agent if it is missing), one per non-cached doc, **each using this exact template**:

```
ROLE: Technical writer. Effort: max (pinned by your agent file) — follow the checklist, do not deliberate, no plan step.
GOAL: Write <output dir>/<file> — "<title>" for <audience>.
TAG: <create|update> (update = the file already exists).

BUDGET (hard): ≤ 12 file reads, ≤ 15 tool calls, one write. Read ranges with the read tool's offset and limit (for example lines 1-120),
never whole large files. Read no project doc except the existing doc of an update and any read-only spec listed in SCOPE. Do not run project commands.

FACTS (authoritative — do not re-derive):
<manifest slice: purpose, stack, commands, entry points, dirs, and the API/model/config lines relevant to THIS doc>

SCOPE (read only these, only as needed):
<≤ 12 paths chosen for this doc>

WRITE:
- Structure: <per-doc outline from §3.4>
- Length: README ≤ 150 lines; others ≤ 400 lines. Short sentences, active voice, no filler.
- Every command, path, endpoint, signature, env var, schema MUST come from FACTS or from a
  file you actually read. Never invent. Unknown but needed → a line `TODO(human): <question>`.
- Secrets: never copy keys/tokens/passwords/internal hosts. Use `<API_KEY>`, `https://api.example.com`.
- Links: relative, inside <output dir>. Code fences tagged with a language.
- Language: <language> (English unless the Gate named another).
- TAG update: read the existing <output dir>/<file> FIRST. Keep content that is still accurate and anything a human added that code cannot reveal (business rationale, decisions, external links); rewrite only stale or wrong parts, and say in `risk` what you removed or heavily rewrote.
- Read-only specs in SCOPE: read them for intended behaviour, but document what the CODE actually does; where code and requirement disagree, describe the code and flag the mismatch in `risk`.
- Architecture, flow and data-model docs: include a small Mermaid diagram (flowchart, sequenceDiagram or erDiagram) that matches the code.
- Never modify any file outside <output dir> (the one exception is a repo-root README refresh row, whose target file is the one file you write). Read-only specs: <paths>.

SELF-VERIFY before returning (cheap, no re-reads):
1. Every command appears in FACTS `Commands:` or in a script/Makefile target you read.
2. Every path you quote exists in SCOPE or FACTS.
3. No secrets. 4. Every relative link targets a file in <output dir>'s planned set.

RETURN EXACTLY 5 LINES:
title=<…>
path=<…>
tier=<HIGH if the final text contains any command, endpoint, signature, schema, config value,
code fence or file path; else LOW>
todos=<count of TODO(human) lines>
risk=<one clause: what you were least sure about, or "none">
```

### 3.4 Per-doc outlines (paste the matching one into the Task)

- **overview.md** — one-paragraph what/why · key features (≤ 6 bullets) · quickstart (install→run→test, copy-pasteable) · project layout table · links to the other docs · license/support.
- **setup-guide.md** — prerequisites w/ versions · install · configuration (env table: var, required?, default, meaning) · run dev · run tests · common errors → fixes · verifying it works.
- **architecture.md** — 1 paragraph overview · component table (component, responsibility, path) · one ASCII/Mermaid diagram of request or data flow · key flows numbered end-to-end w/ `file:line` · design decisions & trade-offs · known limitations.
- **api-reference.md** — grouped by resource · per endpoint/function: signature, purpose, params table, returns, errors, one minimal example · auth section · versioning/stability note.
- **data-model.md** — entity table (name, table/collection, purpose, path) · per entity: field table (name, type, constraints, meaning) · relationships (list or Mermaid ER) · migrations/indexes if present.
- **user-guide.md** — who it's for · what it lets you do · task-oriented walkthroughs ("To do X: 1…2…3") · plain language, zero jargon, no code unless the user really types it · troubleshooting.
- **configuration.md** — full env/config table · per-environment differences · secrets handling policy (placeholders only) · precedence order.
- **deployment.md** — installation prerequisites · target environments · build artifact · install and deploy steps · rollback · health checks/monitoring · scaling notes.
- **test-plan.md** — test types & where they live · how to run each · how to write a new one · fixtures/mocks · coverage expectations · CI behaviour · one test case per requirement when requirement docs exist (id, steps, expected result).
- **handover.md** — system in 1 page · access/accounts checklist (names only, never secrets) · routine operations · incident playbook · open risks & TODOs · who/what to ask next.
- **feature-spec.md** — one section per feature: purpose · behaviour as the code implements it · inputs/outputs · rules and limits · requirement ids covered, with code-versus-requirement mismatches flagged.
- **traceability.md** — table of requirement id · requirement text · implementing file:line · test file:line · status (covered, partial, missing); mismatches flagged, never hidden.
- **technical-overview.md** — status and roadmap-level summary for a PM/leader: what exists · what is in flight · risks · dependencies on people or systems; no code, business content marked as needing the owner's input.
- **admin-guide.md** — admin tasks (user and role management, config switches, jobs) · where each lives in the code or UI · safe operating limits · audit and logging points.
- **dependencies.md** — table of dependency · version · purpose · licence (only when a manifest or lockfile states it) · where it is used.
- **qa-checklist.md** — pre-release checklist grouped by area · how to report a bug (template: steps, expected, actual, environment) · where logs live.

---

## 4. TURN 3 — REVIEW WAVE (api, data model, configuration only)

Skip this turn unless a doc written this run is `api-reference.md`, `data-model.md`, or `configuration.md`. Other docs are checked by the finish bash (commands, links, secrets). Reviewer ≠ the writer, fresh context,
subagent type `z-doc-reviewer` (the installed ZCode agent, Appendix A; the built-in `general-purpose` agent if it is missing). Under SLOW review every document written this run, not only those three: one `z-doc-reviewer` pass per document, in batches (R3), with the review loop rule (one reviewer pass on the whole final diff; fix every BLOCKER or MAJOR on the main thread, tests first, and run the pass again on the new delta until a review is clean, three rounds at most; name what is left in the summary); for a document the test is the finish bash of section 5.

```
ROLE: Technical fact-checker with edit rights. Effort: max. No report-then-fix —
you FIX in place, in the same run.
TARGET: <output dir>/<file>
BUDGET: ≤ 10 reads, ≤ 6 edits, ≤ 18 tool calls. Never run project commands. Never touch
any file but the target.

FACTS: <same manifest slice>
CODE TO CHECK AGAINST: <the writer's scope list>

CHECK EVERY VERIFIABLE CLAIM, in this order (stop at budget, hardest-hitting first):
1. Commands — each exists as a script/Makefile target/CLI entry point. Wrong → fix to the real one.
2. Paths & file names — exist. Wrong → fix or delete the claim.
3. Endpoints/signatures/params/return types — match the source exactly (method, path, name, arity, types).
4. Env vars & config keys — real names, real defaults.
5. Schema/field names & types — match the model definitions.
6. Invented behaviour — any feature, flag or guarantee not present in code: delete it or convert
   to `TODO(human): <question>`.
7. Requirements fidelity (docs that cite read-only requirement files) — the doc says what the CODE does, and every code-versus-requirement mismatch is flagged, not hidden.
8. Completeness — the doc covers its stated scope for its audience; add what is missing from the scope files, or list what you could not cover in `unresolved`.
9. Mermaid diagrams — every node, actor, entity and arrow matches the code; fix or delete the diagram.
10. Secrets — replace any real key/token/host with a placeholder. Blocking.
11. Links — relative links resolve inside <output dir>.
12. Clarity — rewrite any paragraph that is vague, duplicated, or padding. Keep it shorter.
If most of the doc is wrong, do NOT rewrite it: return `verdict=broadly-wrong` with the reasons in `unresolved`.

RETURN EXACTLY 5 LINES:
path=<…>
verdict=<clean|fixed|broadly-wrong>
fixes=<n>
unresolved=<claims you could not verify within budget, or "none">
human=<questions only a human can answer, or "none">
```

A reviewer does NOT rewrite a doc that is mostly wrong: it returns `verdict=broadly-wrong` with the reasons in `unresolved`. `broadly-wrong` → rerun one writer + one fresh reviewer for that doc **together in one small
wave**. Never loop a third time.

---

## 5. TURN 4 — FINISH (one bash + one summary)

```bash
S="${DOCGEN_STATE_DIR:-.zcode/doc-gen}"; D=<output dir>; cd "$D" && { for f in <all selected files>; do [ -s "$f" ] || echo "EMPTY: $f"; done
grep -RhoE '\]\(\.?/?[^)#:]+\.md[^)]*\)' *.md 2>/dev/null | tr -d '()' | sed 's/^\]//;s/#.*//' | sort -u | while read -r l; do [ -e "$l" ] || echo "BROKEN_LINK: $l"; done
grep -RhoE '(npm|pnpm|yarn|pip|python3?|go|cargo|make|mvn|docker|uv)( [a-z][a-zA-Z0-9:._-]*){1,3}' *.md 2>/dev/null | sort -u
grep -RnoE '(sk-[A-Za-z0-9]{12,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY|password[[:space:]]*[:=][[:space:]]*["'"'"'][^"'"'"']{6,})' *.md 2>/dev/null | head -20 | sed 's/^/SECRET_SUSPECT: /'
grep -c 'TODO(human)' *.md 2>/dev/null | grep -v ':0$' | sed 's/^/TODOS: /'
BT=$(printf '\140'); for f in <LOW files>; do grep -qE "$BT$BT$BT|(^|[[:space:]$BT])(npm|pnpm|yarn|pip|python3?|go|cargo|make|mvn|docker) " "$f" 2>/dev/null && echo "LOW_HAS_CODE: $f"; done; } 2>/dev/null; cd - >/dev/null; mkdir -p "$S"; cat > "$S/state.json" <<'EOF'
{"head":"<HEAD>","docs":{"<file>":{"scope":["<paths>"],"tier":"<HIGH|LOW>","head":"<HEAD>"}}}
EOF
```

Then:

- Cross-check the printed command list against `Commands:` — existence only, never execute.
- Fix trivial breakage (`BROKEN_LINK`, stray path) yourself in this same turn with direct edits.
- `SECRET_SUSPECT` → fix immediately, blocking.
- `LOW_HAS_CODE` → one reviewer Task for that doc only (a changed Gate selection is the only other path allowed to add a turn — the two §5 exceptions, R1).
- **Final summary message** (compact): created / updated / `[cached]` docs with paths · index path ·
  `TODO(human)` questions that need a human · every reviewer `unresolved=` and `human=` value that is not "none" · anything still failing after its one retry ·
  note that `<state dir>` is a cache and can be gitignored or deleted. Under SLOW the run then ends with `handoff.py slow-done`: show the summary table in Vietnamese in the chat (columns: the idea, what was done, what verified it; then a `Leftovers:` line and a `Rollback:` line), write a commit message file and a GitLab note file (both English), then run `handoff.py slow-done --check <the finish bash of this section as one command> --message-file <msg> --gitlab-file <note> -- <paths this task changed>`. `slow-done` runs the check and commits those paths; it never pushes and writes no summary file. A cache-hit run changed no file: no check, no notes; run `handoff.py slow-done` with no paths and nothing is committed.

---

## 6. FALLBACK — harness without subagents

For a harness with no subagent tool at all.

Same pipeline, sequential, same inlined briefs. Keep: one batched bash per phase, diff-skip,
self-verify while writing, review HIGH docs only with fresh scoped reads, docs to disk, ≤ 5-line
progress notes. One doc at a time, clearing scope between docs to keep context small. No
speculation. Expect ~1 turn per doc — state that up front and do not add extra passes.

---

## 7. ANTI-PATTERNS (each one costs a turn or a wave)

Reading this skill's non-existent `references/` · one tool call per message · sequential Tasks
· subagents re-reading the manifest from disk · pasting doc bodies into the main thread ·
reviewing LOW docs · a second review pass "to be sure" · asking the user a question the ★ set
already answers · regenerating an unchanged doc · padding the ★ set or a doc with sections
nobody asked for · running the project's build/test commands
just to document them · writing into a requirements/spec file · a plan step inside a writer
subagent.

---

## Appendix A — optional ZCode subagents (paste once, then reference by name)

Both agents are auto-installed from `agents/` into `~/.zcode/agents/` by the installer; this appendix documents what lands there - never hand-copy it.

Cuts per-Task prompt size; effort is pinned in the agent file. `~/.zcode/agents/z-doc-writer.md`:

```markdown
---
name: "z-doc-writer"
description: "Writes one Markdown doc from an inlined fact pack and a scoped file list. Never plans, never deliberates."
color: yellow
thoughtLevel: max
maxTurns: 18
injectAgentsMd: false
---

You write exactly one Markdown file to the path given. Stay inside the BUDGET line, and the one write happens before you stop. Read only the files listed in SCOPE, in
ranges. Every technical claim must trace to FACTS or a file you read; anything else becomes
`TODO(human): …`. Never copy secrets. Never touch files outside the output dir. Return the
5-line block requested, nothing else.
```

`~/.zcode/agents/z-doc-reviewer.md`:

```markdown
---
name: "z-doc-reviewer"
description: "Fact-checks one generated Markdown doc against real source code and fixes it in place."
color: yellow
thoughtLevel: max
maxTurns: 22
injectAgentsMd: false
---

You verify one Markdown file against the code and edit it in place. Stay inside the BUDGET line, and the fixes happen before you stop. You never write a report
instead of a fix. Check commands, paths, endpoints, signatures, env vars, schema fields,
invented behaviour, secrets, links, clarity — in that order, until the budget runs out. Return
the 5-line block requested, nothing else.
```

## Appendix B — harness settings that matter for this pipeline

Writers and reviewers do not pin a model. They use the session model, so switching models
does not require an agent edit. Say the effort in the task prompt (`max` for writers and
reviewers, as their agent files pin it). Do not request JSON schema output. Leave sampling at the provider default.
