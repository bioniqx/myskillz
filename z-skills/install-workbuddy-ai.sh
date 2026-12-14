#!/bin/sh
# Install every z-* skill folder that has SKILL.md at its root, plus those
# skills' subagents and slash commands, into WorkBuddy AI (workbuddy.ai).
#
#   skills    z-<name>/  ->  <data-dir>/skills/z-<name>/   (copied as-is minus junk)
#   agents    <skill>/agents/*.md  ->  <data-dir>/agents/  (thoughtLevel becomes effort)
#   commands  <skill>/commands/*.md -> <data-dir>/commands/ ({{SKILL_DIR}} filled in)
#
# WorkBuddy AI is the international WorkBuddy build. Tencent renamed CodeBuddy to
# WorkBuddy Code (rebrand announced 2026-12-14); the overseas build ships as
# /Applications/WorkBuddy AI.app, applicationName "workbuddy-ai" and
# dataFolderName ".workbuddy-ai" (its bundled cli/product.json). The desktop sets
# CODEBUDDY_CONFIG_DIR to that app home, which the bundled CLI resolves as
# PathUtils.getHomeDir(); the user skill root is getHomeSkillsDir() = <home>/skills,
# the user agent root getHomeAgentsDir() = <home>/agents, and the user command root
# getHomeCommandsDir() = <home>/commands. The desktop daemon also logs its skill
# watcher on <home>/skills. A skill is a folder holding SKILL.md (recursive scan,
# depth 5); the frontmatter name is optional (folder name is the fallback). A user
# subagent is <home>/agents/<name>.md; its frontmatter name must be a lowercase
# hyphenated id, the file name should match it, and unknown keys (thoughtLevel,
# injectAgentsMd) are ignored, so the install translates thoughtLevel into the
# WorkBuddy effort key. A command is <home>/commands/<name>.md with optional
# frontmatter (description, allowed-tools, argument-hint, model).
#
# <data-dir> defaults to <home>/.workbuddy-ai, the app's dataFolderName. --data-dir
# overrides it for a non-default install (WORKBUDDY_CONFIG_DIR/CODEBUDDY_CONFIG_DIR
# users). The installer writes only that tree plus the runtime pin file
# <home>/.zcode/z-flash, which every vendored flash_pin.py reads (the runtime has no
# WorkBuddy-specific pin path). Folders that are not z-* in the target are never
# touched.
#
# A manifest at <data-dir>/z-skills-manifest.txt lists the agents and commands this
# installer wrote. A later run deletes only those entries that left the repo.
# Anything not in the manifest is left alone.
#
# Usage: sh install-workbuddy-ai.sh [--home DIR] [--data-dir DIR] [--dry-run] [--flash glm|deepseek]
# Agents are not pinned to a model. --flash only selects the HTTP fan-out
# (glm or deepseek). GLM_FLASH overrides that pin for one process.
# In an interactive terminal the script waits for Enter before the window closes.
set -eu

HOME_DIR="${HOME:-}"
DATA_DIR=""
DRY=0
FLASH=glm
FLASH_EXPLICIT=0

while [ $# -gt 0 ]; do
    case "$1" in
        --home) [ $# -ge 2 ] || { echo "Error: --home needs a value" >&2; exit 1; }; HOME_DIR="$2"; shift 2 ;;
        --data-dir) [ $# -ge 2 ] || { echo "Error: --data-dir needs a value" >&2; exit 1; }; DATA_DIR="$2"; shift 2 ;;
        --dry-run) DRY=1; shift ;;
        --flash) [ $# -ge 2 ] || { echo "Error: --flash needs glm or deepseek" >&2; exit 1; }; FLASH="$2"; FLASH_EXPLICIT=1; shift 2 ;;
        *) echo "Usage: $0 [--home DIR] [--data-dir DIR] [--dry-run] [--flash glm|deepseek]" >&2; exit 1 ;;
    esac
done

case "$FLASH" in
    glm|deepseek) ;;
    *) echo "Error: --flash must be glm or deepseek, got $FLASH" >&2; exit 1 ;;
esac

# The word written back to the pin file: the provider, unless a saved word is kept below.
PIN="$FLASH"

[ -n "$HOME_DIR" ] || { echo "Error: HOME is unset; pass --home DIR" >&2; exit 1; }
[ -n "$DATA_DIR" ] || DATA_DIR="$HOME_DIR/.workbuddy-ai"

pause() {
    [ -t 0 ] && [ -t 1 ] || return 0
    printf "Press Enter to close. "
    read -r _ || true
}
trap pause EXIT

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SKILLS_DIR="$DATA_DIR/skills"
AGENTS_DIR="$DATA_DIR/agents"
COMMANDS_DIR="$DATA_DIR/commands"
MANIFEST="$DATA_DIR/z-skills-manifest.txt"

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
invoke=""
inv_sep=""
for _folder in $FOLDERS; do
    invoke="${invoke}${inv_sep}\$${_folder}"
    inv_sep=", "
done

# WorkBuddy scans the skills root recursively (depth 5), so a skill that bundles its
# own SKILL.md files (z-awesome-gamedev) exposes those as individual skills too.
nested_n=0
for folder in $FOLDERS; do
    n=$(find "$SCRIPT_DIR/$folder" -name SKILL.md ! -path "$SCRIPT_DIR/$folder/SKILL.md" 2>/dev/null | wc -l | tr -d ' ')
    nested_n=$((nested_n + n))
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

write_command() {
    src=$1
    dest=$2
    skill=$3
    if [ "$DRY" -eq 1 ]; then
        echo "[dry-run] command $(basename "$src") -> $dest"
        return 0
    fi
    python3 - "$src" "$dest" "$skill" <<'PY'
import os, sys
src, dest, skill = sys.argv[1:]
text = open(src, encoding="utf-8").read().replace("{{SKILL_DIR}}", skill)
os.makedirs(os.path.dirname(dest), exist_ok=True)
with open(dest, "w", encoding="utf-8") as fh:
    fh.write(text)
PY
}

# ZCode's thoughtLevel and WorkBuddy's effort are the same knob. The WorkBuddy
# agent parser reads effort (minimal/low/medium/high/xhigh/max) and ignores
# thoughtLevel, so translate it in the installed copy and leave the repo untouched.
write_agent() {
    src=$1
    dest=$2
    if [ "$DRY" -eq 1 ]; then
        echo "[dry-run] agent $(basename "$src") -> $dest"
        return 0
    fi
    python3 - "$src" "$dest" <<'PY'
import os, re, sys
src, dest = sys.argv[1:]
text = open(src, encoding="utf-8").read()
# Only the frontmatter block is rewritten; a body line is never touched.
m = re.match(r"---\n(.*?)\n---\n", text, re.S)
if m:
    fm = re.sub(r"(?m)^thoughtLevel:[ \t]*(low|high|max)[ \t]*$", r"effort: \1", m.group(1))
    text = "---\n" + fm + "\n---\n" + text[m.end():]
os.makedirs(os.path.dirname(dest), exist_ok=True)
with open(dest, "w", encoding="utf-8") as fh:
    fh.write(text)
PY
}

# Read-only pre-flight against what WorkBuddy AI actually does. The skill folder
# is the install identity, but WorkBuddy advertises the frontmatter name, so a
# mismatch is a warning. WorkBuddy falls back to the folder name for a missing
# skill description and to the file name for a missing agent description; this
# repo requires both, so a missing description is an error here. An agent name
# must pass WorkBuddy's lowercase-hyphenated id rule and match its file name.
python3 - "$SCRIPT_DIR" $FOLDERS <<'PY' || exit 1
import os, re, sys
root, bad, warn = sys.argv[1], [], []
folders = sys.argv[2:]
agents_seen, commands_seen, agent_n = {}, {}, 0

def unquote(value):
    return value.strip().strip("\"'").strip()

for folder in folders:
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
    if not desc:
        bad.append("%s: no description" % folder)
    elif len(desc.strip("\"'")) > 1024:
        bad.append("%s: description is %d characters (the repo cap is 1024)" % (folder, len(desc)))
    nm = re.search(r"^name:[ \t]*(.*?)[ \t]*$", fm, re.M)
    if nm and unquote(nm.group(1)) != folder:
        warn.append("%s: frontmatter name %s differs from the folder; WorkBuddy advertises the frontmatter name" % (folder, unquote(nm.group(1))))
    agents = os.path.join(root, folder, "agents")
    if os.path.isdir(agents):
        for fn in sorted(os.listdir(agents)):
            if not fn.endswith(".md"):
                continue
            agent_n += 1
            base = fn[:-3]
            afm = open(os.path.join(agents, fn), encoding="utf-8").read().split("\n---\n", 1)[0]
            an = re.search(r"^name:[ \t]*(.*?)[ \t]*$", afm, re.M)
            name = unquote(an.group(1)) if an else base
            if name != base:
                bad.append("%s: agents/%s frontmatter name %s must match the file name" % (folder, fn, name))
            if not re.match(r"^[a-z][a-z0-9-]*$", name):
                bad.append("%s: agents/%s name %s is not a WorkBuddy lowercase hyphenated id" % (folder, fn, name))
            ad = re.search(r"^description:[ \t]*(.*?)(?=^\S|\Z)", afm, re.S | re.M)
            adesc = " ".join(l.strip() for l in ad.group(1).splitlines()) if ad else ""
            if not adesc.strip("\"'"):
                bad.append("%s: agents/%s has no description" % (folder, fn))
            mt = re.search(r"^maxTurns:[ \t]*(\d+)[ \t]*$", afm, re.M)
            if mt and int(mt.group(1)) < 1:
                bad.append("%s: agents/%s maxTurns must be a positive integer" % (folder, fn))
            if name in agents_seen:
                bad.append("duplicate agent %s in %s and %s" % (name, agents_seen[name], folder))
            agents_seen[name] = folder
    commands = os.path.join(root, folder, "commands")
    if os.path.isdir(commands):
        for fn in sorted(os.listdir(commands)):
            if not fn.endswith(".md"):
                continue
            if not re.match(r"^[A-Za-z0-9][A-Za-z0-9._-]*\.md$", fn):
                bad.append("%s: command name %s is not a portable command file name" % (folder, fn))
            base = fn[:-3]
            if base in commands_seen:
                bad.append("duplicate command %s in %s and %s" % (base, commands_seen[base], folder))
            commands_seen[base] = folder
if agent_n == 0:
    bad.append("no agents/*.md files found under %s" % root)
for line in warn:
    print("WARN: " + line)
for line in bad:
    print("Error: " + line, file=sys.stderr)
sys.exit(1 if bad else 0)
PY

echo "WorkBuddy AI dir: $DATA_DIR$([ "$DRY" -eq 1 ] && echo '  (dry run)')"
echo "== skills"
echo "    dest: $SKILLS_DIR/<name>/   (rm -rf then copy; invoke \$<name>)"
run mkdir -p "$SKILLS_DIR"
skill_files=0
for folder in $FOLDERS; do
    src="$SCRIPT_DIR/$folder"
    [ -d "$src" ] || { echo "Error: $src not found" >&2; exit 1; }
    name="$folder"
    dest="$SKILLS_DIR/$name"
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
    echo "  $dest/   invoke \$$name"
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

echo "== agents"
echo "    dest: $AGENTS_DIR/<name>.md   (overwrite, no backup; agent picker, /agents)"
run mkdir -p "$AGENTS_DIR"
count=0
for folder in $FOLDERS; do
    for f in "$SCRIPT_DIR/$folder/agents/"*.md; do
        [ -f "$f" ] || continue
        count=$((count + 1))
        base=$(basename "$f")
        write_agent "$f" "$AGENTS_DIR/$base"
        echo "    $folder/agents/$base  ->  $AGENTS_DIR/$base"
    done
done
[ "$count" -gt 0 ] || { echo "Error: no agents/*.md files found under $SCRIPT_DIR" >&2; exit 1; }
echo "  $count agent files -> $AGENTS_DIR"

echo "== commands"
echo "    dest: $COMMANDS_DIR/<name>.md   (slash menu; {{SKILL_DIR}} filled in)"
run mkdir -p "$COMMANDS_DIR"
ccount=0
slash=""
slash_sep=""
for folder in $FOLDERS; do
    for f in "$SCRIPT_DIR/$folder/commands/"*.md; do
        [ -f "$f" ] || continue
        ccount=$((ccount + 1))
        base=$(basename "$f")
        write_command "$f" "$COMMANDS_DIR/$base" "$SKILLS_DIR/$folder"
        echo "    $folder/commands/$base  ->  $COMMANDS_DIR/$base   /${base%.md}"
        slash="${slash}${slash_sep}/${base%.md}"
        slash_sep=", "
    done
done
echo "  $ccount command files -> $COMMANDS_DIR"
echo "== skipped"
if [ -n "$SKIPPED" ]; then
    for skip in $SKIPPED; do
        echo "    $SCRIPT_DIR/$skip/   (z-* folder with no SKILL.md at root; not installed)"
    done
else
    echo "    none"
fi

# Leftover installs under the old unprefixed (or *-glm) folder names would
# load a second skill with a confusingly similar name next to the z- one.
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

NEWLIST=$(mktemp)
trap 'rm -f "$NEWLIST"; pause' EXIT
: > "$NEWLIST"
for folder in $FOLDERS; do
    for f in "$SCRIPT_DIR/$folder/agents/"*.md "$SCRIPT_DIR/$folder/commands/"*.md; do
        [ -f "$f" ] || continue
        case "$f" in
            */agents/*) echo "agents/$(basename "$f")" >> "$NEWLIST" ;;
            */commands/*) echo "commands/$(basename "$f")" >> "$NEWLIST" ;;
        esac
    done
done
python3 - "$MANIFEST" "$NEWLIST" "$DATA_DIR" "$DRY" <<'PY'
import os, re, sys
manifest, newlist, data_dir, dry = sys.argv[1:5]
dry = dry == "1"
name_re = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}\.md$")

def ok(rel):
    parts = rel.split("/")
    if len(parts) != 2 or ".." in parts:
        return False
    kind, name = parts
    return kind in ("agents", "commands") and name_re.match(name) is not None

def dest_of(rel):
    root = os.path.realpath(data_dir)
    dest = os.path.realpath(os.path.join(root, rel))
    parent = os.path.realpath(os.path.join(root, rel.split("/")[0]))
    if os.path.commonpath([root, dest]) != root or os.path.commonpath([parent, dest]) != parent:
        sys.stderr.write("Error: refusing to remove %s\n" % rel)
        sys.exit(1)
    return os.path.join(root, rel)

new = []
for line in open(newlist, encoding="utf-8"):
    rel = line.strip()
    if not rel:
        continue
    if not ok(rel):
        sys.stderr.write("Error: bad manifest entry %s\n" % rel)
        sys.exit(1)
    new.append(rel)
new_set = set(new)
old = []
if os.path.isfile(manifest):
    for line in open(manifest, encoding="utf-8"):
        rel = line.strip()
        if rel:
            old.append(rel)
for rel in old:
    if rel in new_set:
        continue
    if not ok(rel):
        sys.stderr.write("Error: bad old manifest entry %s\n" % rel)
        sys.exit(1)
    dest = dest_of(rel)
    if dry:
        print("would remove: " + dest)
        continue
    if os.path.lexists(dest):
        os.remove(dest)
        print("removed: " + dest)
if not dry:
    os.makedirs(os.path.dirname(manifest), exist_ok=True)
    with open(manifest, "w", encoding="utf-8") as fh:
        for rel in sorted(new_set):
            fh.write(rel + "\n")
PY

if [ "$FLASH_EXPLICIT" -eq 0 ] && [ -f "$HOME_DIR/.zcode/z-flash" ]; then
    saved=$(awk 'NF { print $1; exit }' "$HOME_DIR/.zcode/z-flash" 2>/dev/null || true)
    # The runtime lower-cases the saved word, so the match is case-insensitive too.
    saved=$(printf '%s' "$saved" | tr '[:upper:]' '[:lower:]')
    # The pro words deepseek-v4-pro, glm-5.3 and glm-5.4 map to their providers.
    case "$saved" in
        deepseek|ds|deepseek-flash|deepseek-v4-pro) FLASH=deepseek ;;
        glm|glm-5.3-flash|flash|glm-5.3|glm-5.4) FLASH=glm ;;
        *) saved="" ;;
    esac
    # A saved word the runtime knows is kept: a re-install must not drop a pro pin.
    if [ -n "$saved" ]; then PIN="$saved"; fi
fi

echo "== flash"
if [ "$FLASH" = deepseek ]; then
    echo "    pin: deepseek (HTTP fan-out only; agents follow the session model)"
else
    echo "    pin: glm (HTTP fan-out only; agents follow the session model)"
fi
if [ "$PIN" != "$FLASH" ]; then
    echo "    saved pin word kept: $PIN (the HTTP fan-out uses that pro id)"
fi
echo "    file: $HOME_DIR/.zcode/z-flash   (every vendored flash_pin.py reads this path)"
echo "    No agent model id. GLM_FLASH overrides the HTTP pin for one process."

if [ "$DRY" -eq 1 ]; then
    echo
    echo "Dry run. Nothing written."
    exit 0
fi

mkdir -p "$HOME_DIR/.zcode"
printf '%s\n' "$PIN" > "$HOME_DIR/.zcode/z-flash"

if [ -z "$slash" ]; then
    slash_line="No slash commands in the discovered skills."
else
    slash_line="Slash commands are $slash, installed under $COMMANDS_DIR with the skill path filled in."
fi
devteam_block=""
case " $FOLDERS " in
    *" z-dev-team "*)
        devteam_block="
z-dev-team guard hooks are ZCode-only (doctor --harness zcode) and do not run on
WorkBuddy AI; the lanes and the review still work without them."
        ;;
esac
nested_block=""
[ "$nested_n" -eq 0 ] || nested_block="
WorkBuddy scans $SKILLS_DIR recursively: $nested_n nested SKILL.md files inside
the installed skills also appear as individual skills."
plans_block=""
case " $FOLDERS " in
    *" z-writing-plans "*)
        # The hint names the key the pinned provider reads; the other one is ignored there.
        if [ "$FLASH" = deepseek ]; then
            plans_key="DEEPSEEK_API_KEY (DeepSeek key)"
        else
            plans_key="ZAI_API_KEY (GLM Coding Plan key)"
        fi
        plans_block="
Next: export $plans_key and check it with
  python3 $SKILLS_DIR/z-writing-plans/scripts/plan_tool.py doctor --ping"
        ;;
esac

cat <<MSG

Done. Flash pin is $FLASH, recorded in $HOME_DIR/.zcode/z-flash.
Open a NEW WorkBuddy AI conversation: skills load at session start, user agents
appear in the agent picker (/agents), and commands in the slash menu.
$slash_line
Installed $skill_n skills, $count agents and $ccount commands under $DATA_DIR.
$nested_block$devteam_block$plans_block
MSG
