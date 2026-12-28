#!/bin/sh
# z-ship-gate helper: read-only discovery for the pre-commit/push gate.
# Run from inside the repository to ship. Needs POSIX sh + git only.
#
#   gate.sh ci         print the CI/test commands found in CI configs, Makefiles
#                      and manifests to run LOCALLY before commit/push, one CMD:
#                      per line; PICK: names the default.
#                      NO_CI_FOUND means: use the documented command or ask.
#   gate.sh leftovers  print tracked-worktree counts, untracked non-ignored files
#                      (TEMP? = looks like a task's temp file) and junk-looking
#                      gitignored entries. It deletes nothing.
#
# Exit codes: 0 ok, 2 usage error or not a git repo (leftovers).
set -eu

cmd=${1:-}
[ "$cmd" = "ci" ] || [ "$cmd" = "leftovers" ] || {
    echo "usage: gate.sh ci|leftovers" >&2
    exit 2
}

ci() {
    # Remote CI is not the gate; the commands are run locally before commit/push.
    if [ -d .github/workflows ] && [ -n "$(ls .github/workflows 2>/dev/null)" ]; then
        echo "CI_REMOTE: GitHub Actions present (.github/workflows); run the CI commands locally before commit/push, then watch the run after push."
    fi
    [ -f .gitlab-ci.yml ] && echo "CI_REMOTE: GitLab CI present (.gitlab-ci.yml); run the CI commands locally before commit/push, then watch the pipeline after push."
    [ -f .circleci/config.yml ] && echo "CI_REMOTE: CircleCI present (.circleci/config.yml); run the CI commands locally before commit/push."

    pick=""
    if [ -f Makefile ] && grep -Eq '^(test|check|ci|verify):' Makefile; then
        t=$(grep -E '^(test|check|ci|verify):' Makefile | head -n 1 | sed 's/:.*//')
        echo "CMD: make $t"
        pick="make $t"
    fi
    if [ -f package.json ]; then
        for s in test lint typecheck build; do
            if grep -Eq "\"$s\"[[:space:]]*:" package.json; then
                echo "CMD: npm run $s --silent"
                [ -z "$pick" ] && pick="npm run $s --silent"
                break
            fi
        done
    fi
    if [ -f pytest.ini ] || [ -f tox.ini ] || { [ -f pyproject.toml ] && grep -q 'pytest' pyproject.toml; }; then
        echo "CMD: python3 -m pytest -q"
        [ -z "$pick" ] && pick="python3 -m pytest -q"
    elif [ -f manage.py ]; then
        echo "CMD: python3 manage.py test"
        [ -z "$pick" ] && pick="python3 manage.py test"
    elif [ -d tests ] || [ -d test ]; then
        d=$([ -d tests ] && echo tests || echo test)
        echo "CMD: python3 -m unittest discover -s $d -t $d"
        [ -z "$pick" ] && pick="python3 -m unittest discover -s $d -t $d"
    fi
    [ -f Cargo.toml ] && { echo "CMD: cargo test"; [ -z "$pick" ] && pick="cargo test"; }
    [ -f go.mod ] && { echo "CMD: go test ./..."; [ -z "$pick" ] && pick="go test ./..."; }
    if [ -f pom.xml ]; then
        echo "CMD: mvn -q test"
        [ -z "$pick" ] && pick="mvn -q test"
    fi
    if [ -f build.gradle ] || [ -f build.gradle.kts ]; then
        g=$([ -x gradlew ] && echo ./gradlew || echo gradle)
        echo "CMD: $g test"
        [ -z "$pick" ] && pick="$g test"
    fi
    if [ -n "$(ls *.sln 2>/dev/null)" ] || [ -n "$(ls *.csproj 2>/dev/null)" ]; then
        echo "CMD: dotnet test"
        [ -z "$pick" ] && pick="dotnet test"
    fi
    [ -f mix.exs ] && { echo "CMD: mix test"; [ -z "$pick" ] && pick="mix test"; }

    if [ -n "$pick" ]; then
        echo "PICK: $pick"
    else
        echo "NO_CI_FOUND: no Makefile target, manifest script or test dir discovered here."
        echo "  Use the repo's documented test command, or ask; never invent one."
    fi
}

leftovers() {
    git rev-parse --is-inside-work-tree >/dev/null 2>&1 || {
        echo "NOT_A_REPO: run from inside the repository to ship."
        exit 2
    }
    echo "ROOT: $(git rev-parse --show-toplevel)"
    staged=$(git diff --cached --name-only | wc -l | tr -d ' ')
    modified=$(git diff --name-only | wc -l | tr -d ' ')
    echo "TRACKED: $staged staged, $modified modified (unstaged)"
    untracked=$(git ls-files --others --exclude-standard)
    if [ -z "$untracked" ]; then
        echo "UNTRACKED: none"
    else
        echo "UNTRACKED (delete only what this task created):"
        printf '%s\n' "$untracked" | while IFS= read -r f; do
            case "$f" in
                *.tmp|*.temp|*.log|*.bak|*.orig|*.rej|*.swp|*.dump|*.out|*.DS_Store|*~) t="  [TEMP?]" ;;
                scratch*|temp*|tmp*|debug*|*scratch*) t="  [TEMP?]" ;;
                *) t="" ;;
            esac
            echo "  $f$t"
        done
    fi
    ignored=$(git ls-files --others --ignored --exclude-standard --directory 2>/dev/null \
        | grep -E '(^|/)(scratch|temp|tmp|debug)[^/]*$|(\.tmp|\.temp|\.log|\.bak|\.orig|\.rej|\.dump)$' \
        | head -n 20)
    if [ -n "$ignored" ]; then
        echo "IGNORED JUNK CANDIDATES (gitignored; delete only if this task made them):"
        printf '%s\n' "$ignored" | sed 's/^/  /'
    fi
    return 0
}

case "$cmd" in
    ci) ci ;;
    leftovers) leftovers ;;
esac
