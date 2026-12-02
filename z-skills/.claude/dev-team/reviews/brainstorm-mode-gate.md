# Spot review report: gated SLOW mentions must not flip the mode

## Review verdict: APPROVED

## Summary
The gate is implemented exactly as specified: only the SLOW lookup in `mode_of` is gated, coordinates are correct in both folded-phrase and CAPS branches, and all six acceptance criteria are evidenced by tests that pass and a byte-compare of all 8 vendored copies.

## Evidence
- `cd z-skills && git diff -- _shared/handoff.py _shared/tests/test_mode_of.py` → diff shows exactly: `import bisect`, `_GATED_MODE`/`_to_folded`/`_gated`, `gate` param on `_last_mode_pos`, `gate=True` on the SLOW call only, docstring update, and 4 new tests. No other edits.
- Test command → `Ran 13 tests in 0.001s` / `OK` (all 13, including the 4 new ones).
- Vendored identity: `cmp -s _shared/handoff.py z-*/scripts/handoff.py` → `SAME` for all 8 (`z-brainstorming`, `z-dev-team`, `z-doc-generator`, `z-git-diff-summary`, `z-idea-to-spec`, `z-requirements-code-audit`, `z-systematic-debugging`, `z-writing-plans`); `ls z-*/scripts/handoff.py | wc -l` → `8`. Matches the hash approach in `_shared/tests/test_vendored.py:39-47`.
- `grep -n "_last_mode_pos|mode_of|_gated|_to_folded|_GATED_MODE" _shared/handoff.py` → definitions at 624-704; only production caller of `mode_of` is `_prelude` at :981 with the unchanged `(text, stamped)` signature; the FAST call at :692 has no gate, the SLOW call at :693 has `gate=True` (AC2).
- `git status --porcelain` → only the 2 hand-edit files plus the 8 sync outputs are modified; scope honored.
- Explicit class checks, all clean: no placeholders/TODO/stubs in the diff; no swallowed errors added; all 4 new tests assert concrete mode outcomes on real strings (they fail without the gate — the old code returned slow for the policy line); no hard-coded expected values in production code; no fabricated symbols (`bisect` imported at handoff.py:41, `bisect_right` is stdlib; `_to_folded` guards empty `idx` via `max(0, ...)`).
- Coordinate trace (read of handoff.py:633-679): phrase branch slices `folded[max(0, start-40):start]` with folded-coords `m.start()`; CAPS branch converts original-coords via `bisect.bisect_right(idx, offset) - 1` before the same slice. Gate `continue`s the match only, so an earlier ungated SLOW match still sets `slow_at` — later-match-wins and keep-stamp paths untouched (AC3, AC4).

## Findings
No issues found.

## Evidence notes (scope boundary)
- The 40-char window is the pinned heuristic (AC1). A genuine request like "chi khi co yeu cau. Chay SLOW mode ngay" would gate the request too (the clause stays within 40 folded chars even past a period). That is the specified behavior, not a defect; noted only so the heuristics' edge is on record.
