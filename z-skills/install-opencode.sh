#!/bin/sh
# Install every z-* skill folder that has SKILL.md at its root, plus those
# skills' subagents and slash commands, into OpenCode v2.
#
#   skills    z-<name>/  ->  <config>/skills/z-<name>/    (copied as-is minus junk)
#   agents    <skill>/agents/*.md  ->  <config>/agents/<name>.md   (v2 frontmatter, translated)
#   commands  <skill>/commands/*.md -> <config>/commands/<name>.md  ({{SKILL_DIR}} filled in)
#
# <config> is <home>/.config/opencode: OpenCode resolves the global directory from
# HOME (opencode debug paths prints it as `config`), not from XDG_CONFIG_HOME, so
# --home moves it and --config-dir overrides it outright.
#
# Verified against OpenCode v2.5.1 and the v2 docs (skills, agents, commands,
# config, migrate-v1). The rules this script relies on:
#
# SKILLS. A skill is a directory holding SKILL.md; the ID is the path-derived
# folder name and the frontmatter `name` is only a display label. Global root
# ~/.config/opencode/skills; ~/skills and ~/.agents/skills are scanned as
# compatibility roots, and precedence runs built-in < skills <
# .agents/skills < ~/.config/opencode/skills < project .opencode/skills < an
# explicit `skills` config entry, so this install outranks the two shared roots.
# V2 enforces no ID pattern, no 1-64 char limit, no description cap and no size
# cap - so no size gate here. A skill without a description is never advertised
# to the model, which reads as a broken install: that is the one hard error.
# `metadata.opencode/autoinvoke: false` and `disable-model-invocation: true` are
# honored keys that hide a skill from the model's list while keeping it loadable
# by ID, so those only warn.
#
# AGENTS. <config>/agents/<name>.md; frontmatter takes the same fields as an
# `agents.<id>` config entry plus an optional `name` that overrides the
# path-derived ID, and the body becomes the system prompt. `mode` defaults to
# primary on a new agent, so every lane is written with `mode: subagent` or it
# would show up as a main agent instead of a dispatchable child. This installer
# translates the ZCode frontmatter into v2 keys and drops the rest:
#   maxTurns: N              -> steps: N            (both cap the agent's turns)
#   disallowedTools: X, Y    -> permissions: deny for the mapped action
#   color: blue              -> color: "#3b82f6"    (v2 wants six-digit hex)
#   thoughtLevel             -> dropped (v2 sets reasoning effort on a model
#                               variant, provider/model#variant, not per agent)
#   injectAgentsMd           -> dropped (v2 always adds project instructions)
#   model: ...               -> stripped (the lane follows the session model)
# V2 reads a file as v2 as soon as it carries permissions/request/system/disabled
# and then ignores the v1 fields, so the output never mixes the two formats.
#
# COMMANDS. <config>/commands/<name>.md (the singular command/ is still
# discovered); the trimmed body is the prompt template, $ARGUMENTS and $1.. are
# expanded, `!`shell`` runs outside the agent permission flow, and @path is NOT
# expanded in a stored template. {{SKILL_DIR}} is not an OpenCode token either,
# so it is filled with the installed skill directory - the same substitution
# install-zcode.sh makes.
#
# A manifest at <config>/z-skills-manifest.txt lists the agents and commands this
# installer wrote. A later run deletes only those entries that left the repo.
# Anything not in the manifest is left alone. Folders that are not z-* in the
# target are never touched.
#
# Usage: sh install-opencode.sh [--home DIR] [--config-dir DIR] [--dry-run] [--flash glm|deepseek]
# Agents are not pinned to a model. --flash only selects the HTTP fan-out
# (glm or deepseek) through the shared pin file <home>/.zcode/z-flash, which the
# vendored flash_pin.py reads under every harness. GLM_FLASH overrides that pin
# for one process. In an interactive terminal the script waits for Enter before
# the window closes.
set -eu

HOME_DIR="${HOME:-}"
CONFIG_DIR=""
DRY=0
FLASH=glm
FLASH_EXPLICIT=0

while [ $# -gt 0 ]; do
    case "$1" in
        --home) [ $# -ge 2 ] || { echo "Error: --home needs a value" >&2; exit 1; }; HOME_DIR="$2"; shift 2 ;;
        --config-dir) [ $# -ge 2 ] || { echo "Error: --config-dir needs a value" >&2; exit 1; }; CONFIG_DIR="$2"; shift 2 ;;
        --dry-run) DRY=1; shift ;;
        --flash) [ $# -ge 2 ] || { echo "Error: --flash needs glm or deepseek" >&2; exit 1; }; FLASH="$2"; FLASH_EXPLICIT=1; shift 2 ;;
        *) echo "Usage: $0 [--home DIR] [--config-dir DIR] [--dry-run] [--flash glm|deepseek]" >&2; exit 1 ;;
    esac
done

case "$FLASH" in
    glm|deepseek) ;;
    *) echo "Error: --flash must be glm or deepseek, got $FLASH" >&2; exit 1 ;;
esac

# The word written back to the pin file: the provider, unless a saved word is kept below.
PIN="$FLASH"

[ -n "$HOME_DIR" ] || { echo "Error: HOME is unset; pass --home DIR" >&2; exit 1; }
[ -n "$CONFIG_DIR" ] || CONFIG_DIR="$HOME_DIR/.config/opencode"

pause() {
    [ -t 0 ] && [ -t 1 ] || return 0
    printf "Press Enter to close. "
    read -r _ || true
}
trap pause EXIT

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SKILLS_DIR="$CONFIG_DIR/skills"
AGENTS_DIR="$CONFIG_DIR/agents"
COMMANDS_DIR="$CONFIG_DIR/commands"
MANIFEST="$CONFIG_DIR/z-skills-manifest.txt"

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

# Write one v2 agent file: keep name/description/color, map maxTurns to steps,
# turn disallowedTools into deny rules, drop the ZCode-only keys. The body is the
# system prompt and is copied verbatim.
write_agent() {
    src=$1
    dest=$2
    if [ "$DRY" -eq 1 ]; then
        echo "[dry-run] agent $(basename "$src") -> $dest"
        return 0
    fi
    python3 - "$src" "$dest" <<'PY'
import json, os, re, sys

src, dest = sys.argv[1], sys.argv[2]
# ZCode tool name -> the OpenCode v2 permission action it belongs to.
TOOL_ACTION = {
    "write": "edit", "edit": "edit", "multiedit": "edit", "notebookedit": "edit", "patch": "edit",
    "bash": "shell", "shell": "shell",
    "read": "read", "glob": "glob", "grep": "grep", "list": "glob",
    "webfetch": "webfetch", "websearch": "websearch",
    "task": "subagent", "agent": "subagent",
}
# V2 color is a six-digit hex value, so a named color has to be mapped or dropped.
COLOR = {
    "blue": "#3b82f6", "green": "#22c55e", "yellow": "#eab308", "red": "#ef4444",
    "cyan": "#06b6d4", "magenta": "#d946ef", "orange": "#f97316", "purple": "#a855f7",
    "gray": "#6b7280", "grey": "#6b7280",
}

text = open(src, encoding="utf-8").read()
m = re.match(r"---\r?\n(.*?)\r?\n---[ \t]*\r?\n?", text, re.S)
fm, body = (m.group(1), text[m.end():]) if m else ("", text)


def field(key):
    hit = re.search(r"(?m)^" + re.escape(key) + r":[ \t]*(.*)$", fm)
    return hit.group(1).strip() if hit else ""


def unquote(value):
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


name = unquote(field("name")) or os.path.splitext(os.path.basename(src))[0]
desc = unquote(field("description"))
lines = [
    "---",
    "name: " + json.dumps(name, ensure_ascii=False),
    "description: " + json.dumps(desc, ensure_ascii=False),
    # A new agent defaults to primary, so a lane must say subagent explicitly.
    "mode: subagent",
]
steps = unquote(field("maxTurns"))
if steps.isdigit() and int(steps) > 0:
    lines.append("steps: " + steps)
color = COLOR.get(unquote(field("color")).lower())
if color:
    lines.append("color: " + json.dumps(color))
actions = []
for tool in re.split(r"[,\s]+", unquote(field("disallowedTools"))):
    action = TOOL_ACTION.get(tool.strip().lower()) if tool.strip() else None
    if action and action not in actions:
        actions.append(action)
if actions:
    lines.append("permissions:")
    for action in actions:
        lines += ["  - action: " + action, '    resource: "*"', "    effect: deny"]
lines.append("---")
os.makedirs(os.path.dirname(dest), exist_ok=True)
with open(dest, "w", encoding="utf-8") as fh:
    fh.write("\n".join(lines) + "\n\n" + body.lstrip("\r\n"))
PY
}

# Write one command file: keep description, fill {{SKILL_DIR}} with the installed
# skill directory. OpenCode expands $ARGUMENTS in the body itself.
write_command() {
    src=$1
    dest=$2
    skill_dir=$3
    if [ "$DRY" -eq 1 ]; then
        echo "[dry-run] command $(basename "$src") -> $dest"
        return 0
    fi
    python3 - "$src" "$dest" "$skill_dir" <<'PY'
import json, os, re, sys

src, dest, skill_dir = sys.argv[1:]
text = open(src, encoding="utf-8").read()
m = re.match(r"---\r?\n(.*?)\r?\n---[ \t]*\r?\n?", text, re.S)
fm, body = (m.group(1), text[m.end():]) if m else ("", text)
hit = re.search(r"(?m)^description:[ \t]*(.*)$", fm)
desc = hit.group(1).strip() if hit else ""
if len(desc) >= 2 and desc[0] == desc[-1] and desc[0] in "\"'":
    desc = desc[1:-1]
body = body.lstrip("\r\n").replace("{{SKILL_DIR}}", skill_dir)
# A command needs no frontmatter at all: omit it rather than write an empty description.
head = "---\ndescription: " + json.dumps(desc, ensure_ascii=False) + "\n---\n\n" if desc else ""
out = head + body
os.makedirs(os.path.dirname(dest), exist_ok=True)
with open(dest, "w", encoding="utf-8") as fh:
    fh.write(out)
PY
}

# Read-only pre-flight. The skill rules are the ones OpenCode v2 actually enforces;
# the agent and command rules are the v2 frontmatter contract this script emits.
# Nothing is written before this passes.
python3 - "$SCRIPT_DIR" $FOLDERS <<'PY' || exit 1
import os, re, sys

root = sys.argv[1]
folders = sys.argv[2:]
bad, warn = [], []
agents_seen, commands_seen = {}, {}
agent_n = thought = injected = modelline = 0
ID_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")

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
    # A description-less skill installs but is never advertised, so the model can
    # never reach it: reject instead of writing a silently dead skill.
    if not desc.strip().strip("\"'"):
        bad.append("%s: no description (OpenCode installs it but never advertises it)" % folder)
    # The folder name is the skill ID. V2 does not enforce the portable pattern,
    # so a name outside it still loads: warn, never fail.
    if not ID_RE.match(folder):
        warn.append("%s: folder name is outside the recommended ID pattern"
                    " ^[a-z0-9]+(-[a-z0-9]+)*$; the folder name is the skill ID" % folder)
    if re.search(r"(?m)^disable-model-invocation:[ \t]*true[ \t]*$", fm):
        warn.append("%s: disable-model-invocation: true installs the skill but OpenCode never"
                    " advertises it to the model (still loadable by ID)" % folder)
    if re.search(r"(?m)^[ \t]*autoinvoke:[ \t]*false[ \t]*$", fm):
        warn.append("%s: metadata opencode/autoinvoke: false installs the skill but OpenCode never"
                    " advertises it to the model (still loadable by ID)" % folder)

    agents = os.path.join(root, folder, "agents")
    if os.path.isdir(agents):
        for fn in sorted(os.listdir(agents)):
            if not fn.endswith(".md"):
                continue
            agent_n += 1
            afm = open(os.path.join(agents, fn), encoding="utf-8").read().split("\n---\n", 1)[0]
            if fn in agents_seen:
                bad.append("duplicate agent %s in %s and %s" % (fn, agents_seen[fn], folder))
            agents_seen[fn] = folder
            if not re.search(r"(?m)^description:[ \t]*\S", afm):
                bad.append("%s: %s has no description; OpenCode shows nothing in the subagent"
                           " catalog without one" % (folder, fn))
            aname = re.search(r"(?m)^name:[ \t]*(.*)$", afm)
            aname = aname.group(1).strip().strip("\"'") if aname else ""
            if aname and not ID_RE.match(aname):
                warn.append("%s: %s sets name: %s, outside the lowercase hyphenated ID pattern"
                            " ^[a-z0-9]+(-[a-z0-9]+)*$; OpenCode uses it as the agent ID"
                            % (folder, fn, aname))
            if re.search(r"(?m)^thoughtLevel:", afm):
                thought += 1
            if re.search(r"(?m)^injectAgentsMd:", afm):
                injected += 1
            if re.search(r"(?m)^model:", afm):
                modelline += 1

    commands = os.path.join(root, folder, "commands")
    if os.path.isdir(commands):
        for fn in sorted(os.listdir(commands)):
            if not fn.endswith(".md"):
                continue
            stem = fn[:-3]
            if not re.match(r"^[a-z0-9][a-z0-9_:-]{0,63}$", stem):
                bad.append("%s: command name %s is not a lowercase command name" % (folder, stem))
            if stem in commands_seen:
                bad.append("duplicate command %s in %s and %s" % (stem, commands_seen[stem], folder))
            commands_seen[stem] = folder
            body = open(os.path.join(commands, fn), encoding="utf-8").read()
            if "!`" in body:
                warn.append("%s: %s contains a !`shell` block, which OpenCode runs outside the"
                            " agent permission flow" % (folder, fn))

if agent_n == 0:
    bad.append("no agents/*.md files found under %s" % root)
# Aggregated once: the keys are dropped for every agent, so per-agent lines would
# only bury the real warnings.
if thought:
    warn.append("thoughtLevel is not an OpenCode key: dropped from %d agent files"
                " (v2 sets reasoning effort on a model variant, provider/model#variant)" % thought)
if injected:
    warn.append("injectAgentsMd is not an OpenCode key: dropped from %d agent files"
                " (v2 always adds project instructions)" % injected)
if modelline:
    warn.append("model: stripped from %d agent files so the lane follows the session model"
                % modelline)
for line in warn:
    print("WARN: " + line, file=sys.stderr)
for line in bad:
    print("Error: " + line, file=sys.stderr)
sys.exit(1 if bad else 0)
PY

echo "OpenCode config dir: $CONFIG_DIR$([ "$DRY" -eq 1 ] && echo '  (dry run)')"
echo "== skills"
echo "    dest: $SKILLS_DIR/   (rm -rf then copy; ID = folder name, invoke @<id>)"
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

echo "== agents"
echo "    dest: $AGENTS_DIR/<name>.md   (v2 frontmatter; body is the system prompt)"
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
fi

# Leftover installs under the old unprefixed (or *-glm) folder names would load a
# second skill with a confusingly similar name next to the z- one.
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

# OpenCode scans every top-level bundle in the root, so a z-* install this tree no
# longer ships still loads next to the current ones.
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

# OpenCode also scans ~/skills and ~/.agents/skills. A same-named folder
# there loses to this install (the OpenCode-owned root has higher precedence), but
# two definitions of one ID is still a trap: warn, and never touch those trees.
for root_dir in "$HOME_DIR/skills" "$HOME_DIR/.agents/skills"; do
    for folder in $FOLDERS; do
        path="$root_dir/$folder"
        if [ -e "$path" ] || [ -L "$path" ]; then
            echo "WARN: clash: $path carries the same skill ID as the installed $folder; OpenCode loads the ~/.config/opencode copy (higher precedence) and this one shadows it in whatever tool owns that root."
        fi
    done
done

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
python3 - "$MANIFEST" "$NEWLIST" "$CONFIG_DIR" "$DRY" <<'PY'
import os, re, sys

manifest, newlist, root, dry = sys.argv[1:5]
dry = dry == "1"
name_re = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}\.md$")


def ok(rel):
    parts = rel.split("/")
    if len(parts) != 2 or ".." in parts:
        return False
    kind, name = parts
    return kind in ("agents", "commands") and name_re.match(name) is not None


def dest_of(rel):
    base = os.path.realpath(root)
    dest = os.path.realpath(os.path.join(base, rel))
    parent = os.path.realpath(os.path.join(base, rel.split("/")[0]))
    if os.path.commonpath([base, dest]) != base or os.path.commonpath([parent, dest]) != parent:
        sys.stderr.write("Error: refusing to remove %s\n" % rel)
        sys.exit(1)
    return os.path.join(base, rel)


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
echo "    No agent model id. GLM_FLASH overrides the HTTP pin for one process."

if [ "$DRY" -eq 1 ]; then
    echo
    echo "Dry run. Nothing written."
    exit 0
fi

mkdir -p "$HOME_DIR/.zcode"
printf '%s\n' "$PIN" > "$HOME_DIR/.zcode/z-flash"

# Skills support and the agents/commands roots are OpenCode v2 features. A missing
# binary stays silent (the install is valid anyway); another major gets a warning,
# not a failure. Skipped on a dry run: first contact with the binary can create its
# default config dirs under the home.
if command -v opencode >/dev/null 2>&1; then
    ver=$(opencode --version 2>/dev/null || true)
    ver=$(printf '%s' "$ver" | sed -n 's/^.*[^0-9]\{0,\}\([0-9]\{1,\}\.[0-9]\{1,\}\.[0-9]\{1,\}\).*$/\1/p' | head -n 1)
    major=${ver%%.*}
    if [ -n "$major" ] && [ "$major" != "2" ]; then
        echo "WARN: opencode --version reports major $major; skills, agents and commands need OpenCode v2" >&2
    fi
fi

if [ -z "$slash" ]; then
    slash_line="No slash commands in the discovered skills."
else
    slash_line="Slash commands are $slash, installed under $COMMANDS_DIR with the skill path filled in."
fi
devteam_block=""
case " $FOLDERS " in
    *" z-dev-team "*)
        devteam_block="
z-dev-team installs its six agents as OpenCode subagents (mode: subagent). Its guard hooks and
doctor are ZCode-only, so they are not configured here; the devteam scripts detect the harness
from the install path and run without them under OpenCode."
        ;;
esac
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
Open a NEW OpenCode session: agents and skills are read at startup, not on a reload.
$slash_line
Load a skill by its ID with the skill tool, or type @z-brainstorming in the prompt.
Verify the agents with: opencode debug agents
Skills, agents and commands land in $CONFIG_DIR. Project .opencode/skills outranks
this install, which outranks ~/skills and ~/.agents/skills.$devteam_block$plans_block
MSG
