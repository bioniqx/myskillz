#!/bin/sh
# Install every z-* skill folder that has SKILL.md at its root into OpenCode v2.
#
#   skills    z-FOLDER/  ->  HOME/.config/opencode/skills/z-FOLDER/   (copied as-is minus junk)
#
# OpenCode v2 discovers skills in the global user root ~/.config/opencode/skills (--home DIR when
# given, else $HOME): one skill is a top-level directory carrying a SKILL.md (a flat .md at the
# root would also count, but this tree ships none). The folder name is the skill ID: the model
# loads it with the skill tool by that exact ID and a user can mention it as @<folder-name>.
# The frontmatter name is a display label only and every frontmatter key is optional at runtime,
# so there is no name gate here. A skill without a description is never advertised to the model,
# and the hide keys (disable-model-invocation: true, metadata opencode autoinvoke: false)
# unadvertise it while keeping it loadable by ID: the preflight reports all of that before the
# first copy. OpenCode v2 enforces no size limits, so no size gate here. It also scans
# ~/.claude/skills and ~/.agents/skills as global roots; this script warns about same-name
# folders there and never touches those trees.
#
# Skills only: no agents, commands or plugins (the files under agents/ and commands/ are
# ZCode-format, not OpenCode formats) and no opencode.json change (the default root needs none).
# The harness itself is not installed here. Folders that are not z-* in the target are never
# touched. On a real run (not a dry run) the script probes `opencode --version` and warns when
# it reports a non-v2 major; skills support needs OpenCode v2. That probe can make a first-contact
# opencode create its default config dirs under the home, so the dry run skips it.
#
# Usage: sh install-opencode.sh [--home DIR] [--dry-run]
# In an interactive terminal the script waits for Enter before the window closes.
set -eu

HOME_DIR="${HOME:-}"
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
SKILLS_DIR="$HOME_DIR/.config/opencode/skills"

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

# Read-only preflight against what OpenCode v2 actually does. The folder name is the skill ID,
# so a name outside the recommended portable pattern is a warning, not an error (OpenCode still
# loads it). A missing description is a hard error: the folder installs but the model is never
# told the skill exists, which reads as a broken install. The hide keys downgrade to warnings:
# they are honored OpenCode keys, not parse failures.
python3 - "$SCRIPT_DIR" $FOLDERS <<'PY' || exit 1
import os, re, sys
root, bad, warn = sys.argv[1], [], []
for folder in sys.argv[2:]:
    path = os.path.join(root, folder, "SKILL.md")
    if not os.path.isfile(path):
        bad.append("%s: SKILL.md not found" % folder)
        continue
    text = open(path, encoding="utf-8").read()
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    fm = m.group(1) if m else ""
    d = re.search(r"^description:[ \t]*(.*?)(?=^\S|\Z)", fm, re.S | re.M)
    desc = " ".join(l.strip() for l in d.group(1).splitlines()) if d else ""
    head, _, rest = desc.partition(" ")
    if head in (">-", ">", "|-", "|"):
        desc = rest
    if not desc.strip().strip("\"'"):
        bad.append("%s: no description (OpenCode installs it but never advertises it)" % folder)
    if not re.match(r"^[a-z0-9]+(-[a-z0-9]+)*$", folder):
        warn.append("%s: folder name is outside the recommended ID pattern"
                    " ^[a-z0-9]+(-[a-z0-9]+)*$; the folder name is the skill ID" % folder)
    if re.search(r"(?m)^disable-model-invocation:[ \t]*true[ \t]*$", fm):
        warn.append("%s: disable-model-invocation: true installs the skill but OpenCode never"
                    " advertises it to the model (still loadable by ID)" % folder)
    if re.search(r"(?m)^[ \t]+autoinvoke:[ \t]*false[ \t]*$", fm):
        warn.append("%s: metadata autoinvoke: false installs the skill but OpenCode never"
                    " advertises it to the model (still loadable by ID)" % folder)
for line in warn:
    print("WARN: " + line, file=sys.stderr)
for line in bad:
    print("Error: " + line, file=sys.stderr)
sys.exit(1 if bad else 0)
PY

echo "OpenCode skills dir: $SKILLS_DIR$([ "$DRY" -eq 1 ] && echo '  (dry run)')"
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

# OpenCode scans every top-level bundle in the root, so a z-* install this tree no longer
# ships still loads next to the current ones.
ORPHAN=""
for path in "$SKILLS_DIR"/z-*; do
    [ -d "$path" ] || continue
    base=$(basename "$path")
    case " $FOLDERS " in
        *" $base "*) ;;
        *) ORPHAN="$ORPHAN \"$path\""; echo "WARN: orphan: $path is not one of this tree's z-* skills; OpenCode still loads it" ;;
    esac
done
[ -z "$ORPHAN" ] || echo "To remove the orphan installs, run: rm -rf$ORPHAN"

# OpenCode also scans ~/.claude/skills and ~/.agents/skills as global roots; a same-named
# folder there clashes with this install. Warn only: those trees belong to other tools.
for root_dir in "$HOME_DIR/.claude/skills" "$HOME_DIR/.agents/skills"; do
    for folder in $FOLDERS; do
        path="$root_dir/$folder"
        if [ -e "$path" ] || [ -L "$path" ]; then
            echo "WARN: clash: $path carries the same skill name as the installed $folder; OpenCode scans this root too, so the two copies may conflict. Leave it in place if another tool uses it."
        fi
    done
done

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

# Skills support landed in OpenCode v2. A missing binary stays silent (the skills install
# anyway); a binary that reports another major gets a warning, not a failure. Skipped on a
# dry run: first contact with the binary can create its default config dirs under the home.
if command -v opencode >/dev/null 2>&1; then
    ver=$(opencode --version 2>/dev/null || true)
    ver=$(printf '%s' "$ver" | sed -n 's/^.*[^0-9]\{0,\}\([0-9]\{1,\}\.[0-9]\{1,\}\.[0-9]\{1,\}\).*$/\1/p' | head -n 1)
    major=${ver%%.*}
    if [ -n "$major" ] && [ "$major" != "2" ]; then
        echo "WARN: opencode --version reports major $major; skills support needs OpenCode v2" >&2
    fi
fi

cat <<MSG

Done. $skill_files files in $skill_n skill folders -> $SKILLS_DIR.
OpenCode v2 treats each folder as one skill whose ID is the folder name: the model loads it
through the skill tool with that exact ID, and you can type @<id> in the prompt. The global
roots ~/.claude/skills and ~/.agents/skills are scanned too; this install only wrote the
OpenCode-owned root, so nothing there was touched.
NEXT: restart OpenCode so it reloads the installed skills.
MSG
