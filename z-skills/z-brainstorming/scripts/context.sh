#!/bin/sh
# Live context for the z-brainstorming skill, injected before the model reads SKILL.md.
# Contract: read-only (no git index locks), bounded output (<=~55 lines),
# fast on huge repos, ALWAYS exits 0 — a non-zero exit cancels the skill.
cap() { head -n "$1" 2>/dev/null; }
# Subagent lanes. Default 2 (FAST), hard max 3 (SLOW). Empty or non-numeric uses $2.
# HTTP fan-out inside scripts stays at 8; this clamp is Agent calls only.
c8() { case "$1" in ''|*[!0-9]*) echo "${2:-2}" ;; *) if [ "$1" -gt 3 ]; then echo 3; elif [ "$1" -lt 1 ]; then echo 1; else echo "$1"; fi ;; esac; }
export GIT_OPTIONAL_LOCKS=0

skill_dir=$(cd "$(dirname "$0")/.." 2>/dev/null && pwd)
echo "date: $(date +%F)   cwd: $(pwd)"
echo "skill_dir: $skill_dir"
echo "gate: check.py send must print fail=0 before you show a design message (R14). PACE direct, short and fast send none"
echo "gate: open already ran route; ROUTE other than none is binding (R1)"
echo "gate: no write outside .brainstorm/drafts/ until it is approved: RESULT approve yes (check.py approve --asked design, ask.py fast inside open, or under SLOW ask.py chain), or a PACE direct, short or fast NEXT line, or a Width direct or Width short NEXT line (each NEXT line is itself the approval)"

# --- runtime: harness, caps ------------------------------------------------
harness=unknown
if case "$skill_dir" in */.zcode/*) true ;; *) false ;; esac; then harness=zcode
elif [ -n "$CODEX_CI" ] || [ -n "$CODEX_HOME" ]; then harness=codex
elif [ -n "$CLINE_VERSION" ] || [ -n "$ROO_CODE" ]; then harness=cline
elif [ -n "$GEMINI_CLI" ]; then harness=gemini-cli
elif [ -n "$GITHUB_COPILOT_CLI" ]; then harness=copilot-cli
fi
echo "harness: $harness"
LANE_DEF=2
_root=$(git rev-parse --show-toplevel 2>/dev/null || true)
if [ -n "$_root" ] && [ -f "$_root/.claude/dev-team/mode" ]; then
  read -r _lmode _ < "$_root/.claude/dev-team/mode" || _lmode=fast
  [ "$_lmode" = "slow" ] && LANE_DEF=3
fi
echo "caps: lanes=$(c8 "${OC_MAX_LANES:-$LANE_DEF}" "$LANE_DEF") (default $LANE_DEF, hard max 3)"

# --- repo ------------------------------------------------------------------
in_home=no
[ "$(pwd)" = "${HOME:-/nonexistent}" ] || [ "$(pwd)" = "/" ] && in_home=yes

if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  ls_out=$(git ls-files 2>/dev/null)
  files=$(printf '%s' "$ls_out" | awk 'END{print NR+0}')
  dirty=$(git status --porcelain --untracked-files=no 2>/dev/null | wc -l | tr -d ' ')
  echo "git: root=$(git rev-parse --show-toplevel 2>/dev/null) branch=$(git rev-parse --abbrev-ref HEAD 2>/dev/null) tracked=$files modified=$dirty"
  if [ "$files" -le 50 ] 2>/dev/null; then
    echo "files: $([ -n "$ls_out" ] && printf '%s\n' "$ls_out" | tr '\n' ' ')"
  else
    echo "tree: $(printf '%s\n' "$ls_out" | awk -F/ 'NF>1{print $1"/"} NF==1{print "."}' | sort | uniq -c | sort -rn | cap 14 \
      | awk '{printf "%s(%s) ", $2, $1}')"
  fi
elif [ "$in_home" = no ]; then
  echo "git: none"
  echo "top_level: $(ls -A 2>/dev/null | cap 30 | tr '\n' ' ')"
else
  echo "git: none (cwd is home or root — skipped scanning)"
fi

if [ "$in_home" = no ]; then
  m=$(find . -maxdepth 3 \( -name node_modules -o -name .git -o -name vendor -o -name .venv -o -name venv \
        -o -name dist -o -name build -o -name target -o -name .claude \) -prune -o \
      \( -name package.json -o -name pyproject.toml -o -name requirements.txt -o -name go.mod -o -name Cargo.toml \
         -o -name pom.xml -o -name build.gradle -o -name build.gradle.kts -o -name Gemfile -o -name composer.json \
         -o -name '*.csproj' -o -name pubspec.yaml -o -name Package.swift -o -name deno.json \) -print 2>/dev/null | cap 12)
  [ -n "$m" ] && echo "manifests: $(echo "$m" | sed 's|^\./||' | tr '\n' ' ')"
  if [ -f package.json ]; then
    # Squash to one line first so a one-line package.json parses the same as a multi-line one.
    echo "npm_deps: $(tr '\n' ' ' < package.json 2>/dev/null \
      | grep -oE '"(dependencies|devDependencies|peerDependencies)"[[:space:]]*:[[:space:]]*\{[^}]*\}' \
      | sed -E 's/^"[a-zA-Z]+"[[:space:]]*:[[:space:]]*\{//; s/\}$//' \
      | tr ',' '\n' | cut -d: -f1 | tr -d ' "' | grep -v '^$' | cap 30 | tr '\n' ' ')"
  fi
  if [ -f pyproject.toml ]; then
    echo "py_deps: $(awk '/^[[:space:]]*dependencies[[:space:]]*=[[:space:]]*\[/{f=1} f{print} f&&/\][[:space:]]*$/{exit}' pyproject.toml 2>/dev/null \
      | sed 's/^[[:space:]]*dependencies[[:space:]]*=[[:space:]]*\[//; s/\][[:space:]]*$//' | tr ',' '\n' | tr -d ' "' | grep -v '^$' | cap 25 | tr '\n' ' ')"
  elif [ -f requirements.txt ]; then
    echo "py_deps: $(grep -v '^[[:space:]]*#' requirements.txt 2>/dev/null | grep -v '^$' | cap 25 | tr '\n' ' ')"
  fi
  [ -f go.mod ] && echo "go_mod: $(grep -E '^(go |module |[[:space:]]+[a-z].* v[0-9])' go.mod 2>/dev/null | cap 20 | tr -s ' \t' ' ' | tr '\n' ';')"
  [ -f Cargo.toml ] && echo "cargo_deps: $(awk '/^\[dependencies\]/{f=1;next} /^\[/{f=0} f&&NF' Cargo.toml 2>/dev/null | cap 20 | tr -d ' ' | tr '\n' ' ')"
  echo "docs: $(ls -d README* CLAUDE.md AGENTS.md docs doc adr 2>/dev/null | tr '\n' ' ')"
  [ -d docs/specs ] && echo "recent_specs: $(ls -1t docs/specs 2>/dev/null | cap 4 | tr '\n' ' ')"
fi
exit 0
