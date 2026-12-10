#!/bin/sh
# Install every z-* skill folder that has SKILL.md at its root into Hermes Agent.
#
#   skills    z-FOLDER/  ->  <hermes-home>/skills/z-FOLDER/   (copied as-is minus junk)
#
# Hermes home is resolved the way a bare `hermes` resolves it (hermes_cli.main
# ._apply_profile_override, hermes_constants.get_hermes_home): --home DIR when given;
# else $HERMES_HOME, trusted as is only when it points at a profile dir (parent named
# profiles/); else the profile named in <root>/active_profile when it is not "default"
# (a live one at <root>/profiles/<name>; a missing one fails like the CLI does); else
# <root> itself: $HERMES_HOME when set, else $HOME/.hermes. Skills live under
# <hermes-home>/skills.
#
# Hermes scans that root recursively (os.walk), so a skill is ANY folder whose tree
# holds a SKILL.md at any depth: the bundled skills sit in category subfolders
# (skills/<category>/<name>/SKILL.md) and this tree installs at the top level under its
# z- prefix. Never scanned: .git .github .hub .archive .curator_backups .locks
# .hermes-dist .venv venv node_modules site-packages __pycache__ .tox .nox .pytest_cache
# .mypy_cache .ruff_cache, and references/ templates/ assets/ scripts/ inside a folder
# that holds a SKILL.md (payload reached through skill_view, not skills).
#
# Names resolve per tier (project > local > create_dir > external_dirs; this install is
# the local tier). Two different skills under ONE root that share a key - declared name,
# folder name or relative path - are ambiguous: the bare name is refused and each copy
# is listed under its relative path, except a root-level copy whose path is that same
# name: it is not listed and does not load. Identical copies (byte-identical SKILL.md)
# resolve to the shallowest. The preflight therefore rejects duplicates inside this
# tree and warns about foreign skills under the target root that carry one of our names.
# A skill without a frontmatter name falls back to its parent folder name; names are
# truncated at 64 chars (MAX_NAME_LENGTH). The description comes from the frontmatter or
# the first non-heading body line: skills_list caps it at 1024 chars
# (MAX_DESCRIPTION_LENGTH) and never drops the skill, while the system-prompt skill
# index clips it to 60 chars by default (skills.index_desc_limit, 60..1024). skills_list
# parses only the first 4000 chars of SKILL.md, so a frontmatter block spanning past the
# cut may not parse. A platforms: list that does not match the running OS (macos->darwin,
# linux->linux, windows->win32; absent = all) hides the skill on this machine. All of
# that is reported before the first copy. Rules as of upstream v0.23.6 (December 2026).
#
# The harness itself is not installed here; no agents, commands or config.yaml change
# (agents/ and commands/ are ZCode-format files Hermes does not read). Folders that are
# not z-* in the target are never touched.
#
# Usage: sh install-hermes.sh [--home DIR] [--dry-run]
# In an interactive terminal the script waits for Enter before the window closes.
set -eu

HOME_DIR="${HERMES_HOME:-}"
DRY=0
PROFILE=""
HOME_SET=0

while [ $# -gt 0 ]; do
    case "$1" in
        --home) [ $# -ge 2 ] || { echo "Error: --home needs a value" >&2; exit 1; }; HOME_DIR="$2"; HOME_SET=1; shift 2 ;;
        --dry-run) DRY=1; shift ;;
        *) echo "Usage: $0 [--home DIR] [--dry-run]" >&2; exit 1 ;;
    esac
done

# Without --home, follow the CLI: $HERMES_HOME is trusted as is only when it points at
# a profile dir; any other root still reads its active_profile, and a live non-default
# profile there moves the home to <root>/profiles/<name>.
if [ "$HOME_SET" -eq 0 ] && { [ -z "$HOME_DIR" ] || [ "$(basename "$(dirname "$HOME_DIR")")" != "profiles" ]; }; then
    ROOT_DIR="${HOME_DIR:-${HOME:+$HOME/.hermes}}"
    HOME_DIR="$ROOT_DIR"
    if [ -n "$ROOT_DIR" ] && [ -f "$ROOT_DIR/active_profile" ]; then
        PROFILE=$(tr -d '[:space:]' < "$ROOT_DIR/active_profile" 2>/dev/null || true)
        case "$PROFILE" in
            ""|default) PROFILE="" ;;
            *) HOME_DIR="$ROOT_DIR/profiles/$PROFILE" ;;
        esac
    fi
fi

[ -n "$HOME_DIR" ] || { echo "Error: HOME is unset; pass --home DIR" >&2; exit 1; }

pause() {
    [ -t 0 ] && [ -t 1 ] || return 0
    printf "Press Enter to close. "
    read -r _ || true
}
trap pause EXIT

# The CLI refuses to run on a saved profile that is gone. Installing into the default
# profile instead would hide the skills from the user, so stop the same way.
if [ -n "$PROFILE" ] && [ ! -d "$HOME_DIR" ]; then
    echo "Error: saved Hermes profile '$PROFILE' no longer exists at $HOME_DIR." >&2
    echo "Switch back with: hermes profile use default (or pass --home DIR)" >&2
    exit 1
fi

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
# _skill_catalog, agent/skill_utils.py resolve_skill_catalog). utf-8-sig +
# errors="replace" mirrors _read_skill_text: a Notepad BOM or stray byte must not
# break the parse.
python3 - "$SCRIPT_DIR" $FOLDERS <<'PY' || exit 1
import os, re, sys
root, bad, warn = sys.argv[1], [], []
folders = sys.argv[2:]
names = {}
long_index = 0
PLATFORM_MAP = {"macos": "darwin", "linux": "linux", "windows": "win32"}
EXCLUDED = {".git", ".github", ".hub", ".archive", ".curator_backups", ".locks", ".hermes-dist",
            ".venv", "venv", "node_modules", "site-packages", "__pycache__", ".tox", ".nox",
            ".pytest_cache", ".mypy_cache", ".ruff_cache"}
SUPPORT = {"references", "templates", "assets", "scripts"}
# The copy step drops these, so the tree Hermes scans never has them.
PRUNED = EXCLUDED | {"opencode", ".idea"}
for folder in folders:
    # Hermes discovers every SKILL.md under the installed folder, not just the root
    # one (recursive walk), so the duplicate-name scan covers the nested files too.
    skill_mds = []
    for dirpath, dirnames, filenames in os.walk(os.path.join(root, folder)):
        has_skill_md = "SKILL.md" in filenames
        dirnames[:] = [d for d in dirnames if d not in PRUNED and not (has_skill_md and d in SUPPORT)]
        if has_skill_md:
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
    elif name != folder:
        warn.append("%s declares name '%s': Hermes lists, loads and slash-invokes it by"
                    " that name (/%s), not by its folder" % (folder, name, name))
    if len(name) > 64:
        warn.append("%s: name is %d chars; Hermes truncates names at 64"
                    % (folder, len(name)))
    # Hermes keys a skill by declared name and by folder name alike.
    for key in sorted({name, folder}):
        if key in names:
            bad.append("%s: duplicate skill name or folder %s (also %s); two different"
                       " skills under one skills root make the bare name ambiguous in"
                       " Hermes, and a root-level copy whose path is that same name cannot"
                       " be disambiguated, so it does not load by it"
                       % (folder, key, names[key]))
        else:
            names[key] = folder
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
            desc = fallback
        else:
            bad.append("%s: no description in frontmatter and no body line to fall back to"
                       " (Hermes lists it with an empty description)" % folder)
    elif len(desc) > 1024:
        warn.append("%s: description is %d chars; Hermes truncates the catalog description"
                    " at 1024, never drops the skill" % (folder, len(desc)))
    if len(desc) > 60:
        long_index += 1
    p = re.search(r"(?m)^platforms:[ \t]*(.+?)[ \t]*$", fm)
    if p:
        entries = [e.strip().strip("\"'") for e in p.group(1).strip().strip("[]").split(",")
                   if e.strip()]
        if not any(sys.platform.startswith(PLATFORM_MAP.get(e.lower(), e.lower()))
                   for e in entries):
            warn.append("%s: platforms [%s] does not match this OS (%s); Hermes skips the"
                        " skill on this machine" % (folder, ", ".join(entries), sys.platform))
    # Nested SKILL.md files are discovered as standalone skills (name = frontmatter or
    # folder name): their declared and folder names join the same per-root pool.
    for nested in skill_mds[1:]:
        ntext = open(nested, encoding="utf-8-sig", errors="replace").read(4000)
        nm = re.match(r"---\n(.*?)\n---\n", ntext, re.S)
        nn = re.search(r"(?m)^name:[ \t]*(.+?)[ \t]*$", nm.group(1)) if nm else None
        nname = nn.group(1).strip().strip("\"'") if nn else os.path.basename(os.path.dirname(nested))
        owner = "%s (%s)" % (folder, os.path.relpath(os.path.dirname(nested), root))
        for key in sorted({nname, os.path.basename(os.path.dirname(nested))}):
            if key in names:
                bad.append("%s: nested %s duplicates skill name or folder %s (also %s); two"
                           " different skills under one skills root make the bare name"
                           " ambiguous in Hermes, and the root-level copy cannot be"
                           " disambiguated by path, so it stops loading by that name"
                           % (folder, os.path.relpath(nested, root), key, names[key]))
            else:
                names[key] = owner
for line in warn:
    print("WARN: " + line, file=sys.stderr)
if long_index:
    print("NOTE: Hermes clips each skill's description to 60 chars in its system-prompt"
          " skill index (skills.index_desc_limit, 60..1024); %d of %d z- skills are"
          " longer, so trigger words past that cut are not shown there. Raise the limit"
          " in config.yaml if skills go untriggered." % (long_index, len(folders)),
          file=sys.stderr)
for line in bad:
    print("Error: " + line, file=sys.stderr)
sys.exit(1 if bad else 0)
PY

echo "Hermes skills dir: $SKILLS_DIR$([ -n "$PROFILE" ] && echo "  (profile: $PROFILE)")$([ "$DRY" -eq 1 ] && echo '  (dry run)')"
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

# A skill already under the skills root (a bundled category bundle, a hand-made skill)
# that carries one of our names makes the bare name ambiguous, and our root-level copy
# is the one that stops loading by it. Warn only: those skills are not ours. Read-only;
# a missing root walks nothing. _org skill mirrors exist only on builds before 2026-10
# and are token-gated there.
python3 - "$SKILLS_DIR" "$SCRIPT_DIR" $FOLDERS <<'PY'
import os, re, sys
target, repo = sys.argv[1], sys.argv[2]
folders = sys.argv[3:]
EXCLUDED = {".git", ".github", ".hub", ".archive", ".curator_backups", ".locks", ".hermes-dist",
            ".venv", "venv", "node_modules", "site-packages", "__pycache__", ".tox", ".nox",
            ".pytest_cache", ".mypy_cache", ".ruff_cache"}
SUPPORT = {"references", "templates", "assets", "scripts"}

def frontmatter_name(path):
    try:
        text = open(path, encoding="utf-8-sig", errors="replace").read(4000)
    except OSError:
        return ""
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    n = re.search(r"(?m)^name:[ \t]*(.+?)[ \t]*$", m.group(1)) if m else None
    return n.group(1).strip().strip("\"'") if n else ""

# Hermes keys every skill by declared name, folder name and relative path; for a
# top-level install the relative path is the folder name.
ours = {}
for folder in folders:
    ours[folder] = folder
    declared = frontmatter_name(os.path.join(repo, folder, "SKILL.md"))
    if declared:
        ours[declared] = folder
if not os.path.isdir(target):
    sys.exit(0)
for dirpath, dirnames, filenames in os.walk(target):
    has_skill_md = "SKILL.md" in filenames
    dirnames[:] = [d for d in dirnames if d not in EXCLUDED and d != "_org"
                   and not (has_skill_md and d in SUPPORT)]
    first = os.path.relpath(dirpath, target).split(os.sep)[0]
    if dirpath != target and first in folders:
        dirnames[:] = []  # our own install, re-copied above
        continue
    if "SKILL.md" not in filenames:
        continue
    skill_md = os.path.join(dirpath, "SKILL.md")
    alias = next((k for k in (frontmatter_name(skill_md), os.path.basename(dirpath)) if k in ours), None)
    if alias is None:
        continue
    # Identical copies of one skill resolve to the shallowest path (ours): no clash.
    try:
        same = open(skill_md, "rb").read() == open(os.path.join(repo, ours[alias], "SKILL.md"), "rb").read()
    except OSError:
        same = False
    if same:
        continue
    print("WARN: clash: %s carries the name or folder %s, also used by this tree's %s;"
          " two different skills under one root make the bare name ambiguous in Hermes"
          " and the root-level z- copy is the one that stops loading by name"
          % (skill_md, alias, ours[alias]))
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
ones live in category subfolders, these stay at the top level under their z- prefix. Every
installed skill is also a slash command: /<name>. skills_list caps names at 64 chars and
descriptions at 1024; the system-prompt skill index clips each description to 60 chars by
default (skills.index_desc_limit, 60..1024), so trigger words past that cut stay unseen.
NEXT: a new session lists the z- skills right away. An open conversation gets a one-time
note on your next message and picks them up in its system prompt at the next compaction;
run /reload skills there to refresh the /z-... slash commands. The agent may patch a skill
it loads, and a re-install overwrites such edits (hermes curator lock <skill> on newer
builds stops agent writes).
MSG
