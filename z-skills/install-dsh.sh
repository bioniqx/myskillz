#!/bin/sh
# Install every z-* skill folder that has SKILL.md at its root into DeepSeek Harness (dsh).
#
#   skills    z-FOLDER/  ->  DSH_HOME/skills/z-FOLDER/   (copied as-is minus junk)
#
# dsh discovers skills in the rank-400 user root under its home: --home DIR when given, else
# $DSH_HOME, else $HOME/.dsh. A skill is a FOLDER/SKILL.md directory bundle at the top level
# of a scanned root; nested SKILL.md files are deliberately not discovered. dsh requires YAML
# frontmatter with a kebab-case name and a non-empty description, skips a skill carrying a
# legacy invocation key, and keeps only the first of two same-name skills; the preflight
# below reports all of that before the first copy. dsh truncates catalog descriptions at 500
# characters (default) but never drops a skill or a body for size, so no size gate here.
#
# The harness itself is not installed here; see the harness README. Folders that are not
# z-* in the target are never touched. The script does not read or write any dsh config.
#
# Usage: sh install-dsh.sh [--home DIR] [--dry-run]
# In an interactive terminal the script waits for Enter before the window closes.
set -eu

HOME_DIR="${DSH_HOME:-${HOME:+$HOME/.dsh}}"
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

# Read-only pre-flight against what dsh actually enforces. A skill without parseable
# frontmatter, without a kebab-case name or a description, or with a legacy invocation key is
# skipped with a warning dsh logs but never shows the model, so it is caught here instead.
# Two skills with the same name install as one: dsh keeps the first and hides the rest. A long
# description is only truncated in the session catalog, never dropped.
python3 - "$SCRIPT_DIR" $FOLDERS <<'PY' || exit 1
import os, re, sys
root, bad, long_desc = sys.argv[1], [], []
names = {}
LEGACY = ("disableModelInvocation", "modelInvocable", "userInvocable")
BOOLEANS = {"true", "false", "yes", "no", "on", "off", "1", "0"}
for folder in sys.argv[2:]:
    path = os.path.join(root, folder, "SKILL.md")
    if not os.path.isfile(path):
        bad.append("%s: SKILL.md not found" % folder)
        continue
    text = open(path, encoding="utf-8").read()
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    fm = m.group(1) if m else ""
    if not fm:
        bad.append("%s: no YAML frontmatter (dsh skips it)" % folder)
        continue
    for key in LEGACY:
        if re.search(r"(?m)^%s[ \t]*:" % key, fm):
            bad.append("%s: frontmatter %s is rejected by dsh; use the kebab-case key"
                       " disable-model-invocation or user-invocable" % (folder, key))
    for key in ("disable-model-invocation", "user-invocable"):
        v = re.search(r"(?m)^%s[ \t]*:[ \t]*(.+?)[ \t]*$" % key, fm)
        if v and v.group(1).strip("\"'").lower() not in BOOLEANS:
            bad.append("%s: %s must be a boolean (dsh skips the skill otherwise)" % (folder, key))
    d = re.search(r"^description:[ \t]*(.*?)(?=^\S|\Z)", fm, re.S | re.M)
    desc = " ".join(l.strip() for l in d.group(1).splitlines()) if d else ""
    head, _, rest = desc.partition(" ")
    if head in (">-", ">", "|-", "|"):
        desc = rest
    desc = desc.strip().strip("\"'")
    if not desc:
        bad.append("%s: no description (dsh skips it)" % folder)
    elif len(desc) > 500:
        long_desc.append("%s (%d)" % (folder, len(desc)))
    n = re.search(r"(?m)^name:[ \t]*(.+)$", fm)
    name = n.group(1).strip().strip("\"'") if n else ""
    if not name:
        bad.append("%s: no name in frontmatter (dsh skips it)" % folder)
    elif not re.match(r"^[a-z0-9]+(-[a-z0-9]+)*$", name):
        bad.append("%s: name %s is not kebab-case (dsh skips it)" % (folder, name))
    elif name in names:
        bad.append("%s: duplicate skill name %s (also %s); dsh keeps one and hides the other"
                   % (folder, name, names[name]))
    else:
        names[name] = folder
if long_desc:
    print("WARN: %d descriptions exceed the 500-character catalog cap and are truncated there,"
          " not dropped: %s" % (len(long_desc), ", ".join(long_desc)), file=sys.stderr)
for line in bad:
    print("Error: " + line, file=sys.stderr)
sys.exit(1 if bad else 0)
PY

echo "dsh skills dir: $SKILLS_DIR$([ "$DRY" -eq 1 ] && echo '  (dry run)')"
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

# Leftover installs under the old unprefixed (or -glm) folder names would load a second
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

# dsh scans every top-level bundle in the root, so a z-* install this tree no longer ships
# still loads next to the current ones.
ORPHAN=""
for path in "$SKILLS_DIR"/z-*; do
    [ -d "$path" ] || continue
    base=$(basename "$path")
    case " $FOLDERS " in
        *" $base "*) ;;
        *) ORPHAN="$ORPHAN \"$path\""; echo "WARN: orphan: $path is not one of this tree's z-* skills; dsh still loads it" ;;
    esac
done
[ -z "$ORPHAN" ] || echo "To remove the orphan installs, run: rm -rf$ORPHAN"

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
dsh watches this root, so new and changed skills reach the next model step without a
restart; a new session lists them in its first-step catalog. A skill loads by its
frontmatter name, and a user can invoke it directly with /<name>.
MSG
