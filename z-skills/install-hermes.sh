#!/bin/sh
# Install every z-* skill folder that has SKILL.md at its root into Hermes Agent.
#
#   skills    z-FOLDER/  ->  HERMES_HOME/skills/z-FOLDER/   (copied as-is minus junk)
#
# Hermes home resolution mirrors the harness itself (hermes_constants.get_hermes_home):
# --home DIR when given, else $HERMES_HOME, else $HOME/.hermes. Skills live under
# <hermes-home>/skills. Hermes scans that root recursively (os.walk), so a skill is ANY
# folder whose tree holds a SKILL.md at any depth; the bundled skills sit in category
# subfolders (skills/<category>/<name>/SKILL.md, which becomes the catalog category) and
# this tree installs at the top level under its z- prefix. Support dirs inside a skill
# root (references/, templates/, assets/, scripts/) are loaded via skill_view, never
# scanned as standalone skills; walk-pruned dirs: .git .github .hub .archive
# .curator_backups .venv venv node_modules site-packages __pycache__ .tox .nox
# .pytest_cache .mypy_cache .ruff_cache, plus the token-gated _org mirrors.
#
# Dedup is by frontmatter name, first-wins over scan order (trusted project dirs, then
# this skills root, then external dirs from config; within a root, sorted path order) —
# a duplicate name silently hides the second copy, so the preflight rejects it. A skill
# without a frontmatter name falls back to its parent folder name; names are truncated
# at 64 chars (MAX_NAME_LENGTH). The catalog description comes from the frontmatter, or
# the first non-heading body line, and is truncated at 1024 chars (MAX_DESCRIPTION_LENGTH),
# never dropped — unlike ZCode, no size gate here. Hermes parses only the first 4000
# chars of SKILL.md, so a frontmatter block spanning past the cut may not parse. A
# platforms: list that does not match the running OS (macos->darwin, linux->linux,
# windows->win32; absent = all) makes Hermes skip the skill on this machine: all of
# that is reported before the first copy.
#
# The harness itself is not installed here; no agents, commands or config.yaml change
# (agents/ and commands/ are ZCode-format files Hermes does not read). Folders that are
# not z-* in the target are never touched.
#
# Usage: sh install-hermes.sh [--home DIR] [--dry-run]
# In an interactive terminal the script waits for Enter before the window closes.
set -eu

HOME_DIR="${HERMES_HOME:-${HOME:+$HOME/.hermes}}"
DRY=0

while [ $# -gt 0 ]; do
    case "$1" in
        --home) [ $# -ge 2 ] || { echo "Error: --home needs a value" >&2; exit 1; }; HOME_DIR="$2"; shift 2 ;;
        --dry-run) DRY=1; shift ;;
        *) echo "Usage: $0 [--home DIR] [--dry-run]" >&2; exit 1 ;;
    esac
done

[ -n "$HOME_DIR" ] || { echo "Error: HOME is unset; pass --home DIR" >&2; exit 1; }

pause() {
    [ -t 0 ] && [ -t 1 ] || return 0
    printf "Press Enter to close. "
    read -r _ || true
}
trap pause EXIT

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SKILLS_DIR="$HOME_DIR/skills"

command -v python3 >/dev/null 2>&1 || { echo "Error: python3 not found" >&2; exit 1; }

# Discover installable skills: directories named z-* with SKILL.md at the root.
FOLDERS=$(
    for d in "$SCRIPT_DIR"/z-*; do
        [ -d "$d" ] || continue
        [ -f "$d/SKILL.md" ] || continue
        basename "$d"
    done | sort | tr '\n' ' '
)
FOLDERS=${FOLDERS%" "}
SKIPPED=$(
    for d in "$SCRIPT_DIR"/z-*; do
        [ -d "$d" ] || continue
        [ -f "$d/SKILL.md" ] && continue
        basename "$d"
    done | sort | tr '\n' ' '
)
SKIPPED=${SKIPPED%" "}
[ -n "$FOLDERS" ] || { echo "Error: no z-*/SKILL.md folders under $SCRIPT_DIR" >&2; exit 1; }
skill_n=0
for _folder in $FOLDERS; do
    skill_n=$((skill_n + 1))
done

run() { if [ "$DRY" -eq 1 ]; then echo "[dry-run] $*"; else "$@"; fi; }

# Print relative file paths under root, skipping the same junk the copy step deletes.
list_rel_files() {
    python3 - "$1" <<'PY'
import os, sys
root = sys.argv[1]
skip_dir = {"opencode", ".idea", "__pycache__"}
out = []
for dirpath, dirnames, filenames in os.walk(root):
    dirnames[:] = [d for d in dirnames if d not in skip_dir]
    for fn in filenames:
        if fn == ".DS_Store" or fn.endswith(".pyc"):
            continue
        rel = os.path.relpath(os.path.join(dirpath, fn), root)
        out.append(rel.replace("\\", "/"))
for rel in sorted(out):
    print(rel)
PY
}

# Read-only preflight against what Hermes actually does (tools/skills_tool.py
# _find_all_skills, agent/skill_utils.py). utf-8-sig + errors="replace" mirrors
# _read_skill_text: a Notepad BOM or stray byte must not break the parse.
python3 - "$SCRIPT_DIR" $FOLDERS <<'PY' || exit 1
import os, re, sys
root, bad, warn = sys.argv[1], [], []
names = {}
PLATFORM_MAP = {"macos": "darwin", "linux": "linux", "windows": "win32"}
EXCLUDED = {".git", ".github", ".hub", ".archive", ".curator_backups", ".venv", "venv",
            "node_modules", "site-packages", "__pycache__", ".tox", ".nox",
            ".pytest_cache", ".mypy_cache", ".ruff_cache"}
for folder in sys.argv[2:]:
    # Hermes discovers every SKILL.md under the installed folder, not just the root
    # one (recursive walk), so the duplicate-name scan covers the nested files too.
    skill_mds = []
    for dirpath, dirnames, filenames in os.walk(os.path.join(root, folder)):
        dirnames[:] = [d for d in dirnames if d not in EXCLUDED]
        if "SKILL.md" in filenames:
            skill_mds.append(os.path.join(dirpath, "SKILL.md"))
    path = os.path.join(root, folder, "SKILL.md")
    if not os.path.isfile(path):
        bad.append("%s: SKILL.md not found" % folder)
        continue
    text = open(path, encoding="utf-8-sig", errors="replace").read()
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    fm = m.group(1) if m else ""
    if not fm:
        warn.append("%s: no --- frontmatter block; Hermes reads the name from the folder"
                    " name and the description from the first body line" % folder)
    elif m.end() > 4000:
        warn.append("%s: frontmatter block is %d chars; Hermes parses only the first 4000"
                    " chars of SKILL.md, so the frontmatter may not parse there"
                    % (folder, m.end()))
    n = re.search(r"(?m)^name:[ \t]*(.+?)[ \t]*$", fm)
    name = n.group(1).strip().strip("\"'") if n else ""
    if not name:
        warn.append("%s: no name in frontmatter; Hermes falls back to the folder name (%s)"
                    % (folder, folder))
        name = folder
    elif len(name) > 64:
        warn.append("%s: name is %d chars; Hermes truncates names at 64"
                    % (folder, len(name)))
    if name in names:
        bad.append("%s: duplicate skill name %s (also %s); Hermes keeps the first match in"
                   " its scan order and hides the other" % (folder, name, names[name]))
    else:
        names[name] = folder
    d = re.search(r"^description:[ \t]*(.*?)(?=^\S|\Z)", fm, re.S | re.M)
    desc = " ".join(l.strip() for l in d.group(1).splitlines()) if d else ""
    head, _, rest = desc.partition(" ")
    if head in (">-", ">", "|-", "|"):
        desc = rest
    desc = desc.strip().strip("\"'")
    if not desc:
        body = text[m.end():] if m else text
        fallback = next((ln.strip() for ln in map(str.strip, body.strip().split("\n"))
                         if ln and not ln.startswith("#")), "")
        if fallback:
            warn.append("%s: no description in frontmatter; Hermes falls back to the first"
                        " body line of SKILL.md" % folder)
        else:
            bad.append("%s: no description in frontmatter and no body line to fall back to"
                       " (Hermes lists it with an empty description)" % folder)
    elif len(desc) > 1024:
        warn.append("%s: description is %d chars; Hermes truncates the catalog description"
                    " at 1024, never drops the skill" % (folder, len(desc)))
    p = re.search(r"(?m)^platforms:[ \t]*(.+?)[ \t]*$", fm)
    if p:
        entries = [e.strip().strip("\"'") for e in p.group(1).strip().strip("[]").split(",")
                   if e.strip()]
        if not any(sys.platform.startswith(PLATFORM_MAP.get(e.lower(), e.lower()))
                   for e in entries):
            warn.append("%s: platforms [%s] does not match this OS (%s); Hermes skips the"
                        " skill on this machine" % (folder, ", ".join(entries), sys.platform))
    # Nested SKILL.md files are discovered as standalone skills (name = frontmatter or
    # folder name): their names join the same first-wins pool.
    for nested in skill_mds[1:]:
        ntext = open(nested, encoding="utf-8-sig", errors="replace").read(4000)
        nm = re.match(r"---\n(.*?)\n---\n", ntext, re.S)
        nn = re.search(r"(?m)^name:[ \t]*(.+?)[ \t]*$", nm.group(1)) if nm else None
        nname = nn.group(1).strip().strip("\"'") if nn else os.path.basename(os.path.dirname(nested))
        if nname in names:
            bad.append("%s: nested %s duplicates skill name %s (also %s); Hermes keeps the"
                       " first match in its scan order and hides the other"
                       % (folder, os.path.relpath(nested, root), nname, names[nname]))
        else:
            names[nname] = "%s (%s)" % (folder, os.path.relpath(os.path.dirname(nested), root))
for line in warn:
    print("WARN: " + line, file=sys.stderr)
for line in bad:
    print("Error: " + line, file=sys.stderr)
sys.exit(1 if bad else 0)
PY

echo "Hermes skills dir: $SKILLS_DIR$([ "$DRY" -eq 1 ] && echo '  (dry run)')"
echo "== skills"
echo "    dest: $SKILLS_DIR/   (rm -rf then copy)"
run mkdir -p "$SKILLS_DIR"
skill_files=0
for folder in $FOLDERS; do
    src="$SCRIPT_DIR/$folder"
    [ -d "$src" ] || { echo "Error: $src not found" >&2; exit 1; }
    dest="$SKILLS_DIR/$folder"
    run rm -rf "$dest"
    run mkdir -p "$dest"
    if [ "$DRY" -eq 0 ]; then
        # cp, not a tar pipe: macOS tar adds com.apple.provenance xattrs the extracting side cannot write.
        cp -R "$src/." "$dest/"
        find "$dest" \( -name opencode -o -name .DS_Store -o -name .idea -o -name __pycache__ -o -name '*.pyc' \) -prune -exec rm -rf {} +
        tree="$dest"
    else
        tree="$src"
    fi
    n=0
    echo "  $dest/"
    while IFS= read -r rel; do
        [ -n "$rel" ] || continue
        echo "    $rel"
        n=$((n + 1))
    done <<EOF
$(list_rel_files "$tree")
EOF
    echo "    ($n files)"
    skill_files=$((skill_files + n))
done
echo "  $skill_files files in $skill_n skill folders -> $SKILLS_DIR"

# Leftover installs under the old unprefixed (or *-glm) folder names would load a second
# skill with a confusingly similar name next to the z- one.
STALE=""
for folder in $FOLDERS; do
    for old in "glm-${folder#z-}" "${folder#z-}" "${folder#z-}-glm"; do
        path="$SKILLS_DIR/$old"
        if [ -e "$path" ] || [ -L "$path" ]; then
            echo "WARN: stale: $path is an old install of $folder; the new install is $SKILLS_DIR/$folder"
            STALE="$STALE \"$path\""
        fi
    done
done
[ -z "$STALE" ] || echo "To remove the stale installs, run: rm -rf$STALE"

# Hermes scans every folder holding a SKILL.md, so a z-* install this tree no longer
# ships still loads next to the current ones.
ORPHAN=""
for path in "$SKILLS_DIR"/z-*; do
    [ -d "$path" ] || continue
    base=$(basename "$path")
    case " $FOLDERS " in
        *" $base "*) ;;
        *) ORPHAN="$ORPHAN \"$path\""; echo "WARN: orphan: $path is not one of this tree's z-* skills; Hermes still loads it" ;;
    esac
done
[ -z "$ORPHAN" ] || echo "To remove the orphan installs, run: rm -rf$ORPHAN"

# First-wins dedup is by frontmatter name across everything Hermes scans, so a skill
# already under the skills root (a bundled category bundle, a hand-made skill) using one
# of our names hides one of the two copies. Warn only: those skills are not ours.
# Read-only; a missing root walks nothing. _org mirrors are token-gated and skipped.
python3 - "$SKILLS_DIR" "$SCRIPT_DIR" $FOLDERS <<'PY'
import os, re, sys
target, repo = sys.argv[1], sys.argv[2]
folders = sys.argv[3:]
EXCLUDED = {".git", ".github", ".hub", ".archive", ".curator_backups", ".venv", "venv",
            "node_modules", "site-packages", "__pycache__", ".tox", ".nox",
            ".pytest_cache", ".mypy_cache", ".ruff_cache"}

def name_of(path):
    try:
        text = open(path, encoding="utf-8-sig", errors="replace").read(4000)
    except OSError:
        return ""
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    n = re.search(r"(?m)^name:[ \t]*(.+?)[ \t]*$", m.group(1)) if m else None
    return n.group(1).strip().strip("\"'") if n else os.path.basename(os.path.dirname(path))

ours = {}
for folder in folders:
    ours[name_of(os.path.join(repo, folder, "SKILL.md")) or folder] = folder
if not os.path.isdir(target):
    sys.exit(0)
for dirpath, dirnames, filenames in os.walk(target):
    rel_parts = []
    head = target
    for part in os.path.relpath(dirpath, target).split(os.sep):
        if part != ".":
            rel_parts.append(part)
    dirnames[:] = [d for d in dirnames if d not in EXCLUDED and d != "_org"]
    if rel_parts and rel_parts[0] in set(folders):
        dirnames[:] = []
        continue
    if "SKILL.md" in filenames:
        name = name_of(os.path.join(dirpath, "SKILL.md"))
        if name in ours:
            print("WARN: clash: %s carries the frontmatter name %s, also used by this"
                  " tree's %s; Hermes keeps the first match in its scan order, so one of"
                  " the two may not load" % (os.path.join(dirpath, "SKILL.md"), name,
                                             ours[name]))
PY

echo "== skipped"
if [ -n "$SKIPPED" ]; then
    for skip in $SKIPPED; do
        echo "    $SCRIPT_DIR/$skip/   (z-* folder with no SKILL.md at root; not installed)"
    done
fi

if [ "$DRY" -eq 1 ]; then
    echo
    echo "Dry run. Nothing written."
    exit 0
fi

cat <<MSG

Done. $skill_files files in $skill_n skill folders -> $SKILLS_DIR.
Hermes scans this root recursively: any folder holding a SKILL.md is a skill, the bundled
ones live in category subfolders, these stay at the top level under their z- prefix. The
model loads a skill by its frontmatter name (folder name as fallback) through skills_list
/ skill_view; names truncate at 64 chars and the catalog description at 1024.
NEXT: no restart needed - a running session refreshes its catalog within ~30 seconds of
the change; in a new session call skills_list to see the z- skills.
MSG
