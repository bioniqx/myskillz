#!/usr/bin/env python3
"""Pick the sibling z-* skills a request needs, and print one brief per skill.

The catalog is the frontmatter of every z-*/SKILL.md under the skills root
that holds this skill (and under the harness skill dirs that exist). pick
ranks it against the request and prints a COMBO line naming up to three
candidates whose matched tokens cover different parts of the request. call
prints, for each name it is given, the lane brief a subagent needs, the
hand-off an engine skill needs, or the SKIP / FAIL that keeps the run honest.

  skills.py pick [--root DIR] [--max N]
                  stdin: the request. Prints CATALOG, one CANDIDATE line per
                  ranked skill (or CANDIDATE none), COMBO with the suggested
                  combination (or COMBO none), then NEXT and RESULT pick.
                  Always exit 0.
  skills.py call --to A,B,C [--root DIR] [--cap N] [--why TEXT]
                  stdin: the request. One block per name in the order given:
                  a LENS block with its PROMPT, an ENGINE block with its
                  HANDOFF, or SKIP / FAIL. Then the WAVE lines, one NEXT line
                  and RESULT call. Always exit 0.

Exit 2 is a usage error: --to missing or empty, --cap or --max not a positive
integer, or an unknown subcommand. stdlib only: no network, no writes.
handoff.py next to this file owns the engine list, the folding and the lane
policy; this file never changes it.
"""
from __future__ import annotations

import argparse
import math
import os
import re
import sys

import handoff

SELF = "z-brainstorming"
# HERE is this scripts folder. The own skills root is the folder that holds
# this skill's own folder: scripts/ sits one level below z-brainstorming/.
HERE = os.path.dirname(os.path.abspath(__file__))
OWN_ROOT = os.path.dirname(os.path.dirname(HERE))
HANDOFF_PY = os.path.join(HERE, "handoff.py")
CHECK_PY = os.path.join(HERE, "check.py")
SKILLS_PY = os.path.join(HERE, "skills.py")

# After the root holding this skill: the other places a harness keeps skills.
OTHER_ROOTS = (
    "~/.zcode/skills",
    ".zcode/skills",
    "~/.workbuddy-ai/skills",
    ".workbuddy-ai/skills",
    ".agents/skills",
    "~/.agents/skills",
)

# field, entry key, weight. A request token scores once, at the first field
# (highest first) that holds it.
FIELDS = (("name", "name", 3), ("when_to_use", "when", 2), ("description", "description", 1))
BLOCK_INDICATORS = (">-", "|-", ">", "|")
FRONT_KEY = re.compile(r"([A-Za-z0-9_-]+):\s*(.*)$")
WORD = re.compile(r"[a-z0-9]+")
DEFAULT_WHY = "skills.py call"
LEAD = "one skill per call, all in ONE message. "
ENGINE_RULE = "Every ENGINE block is the hand-off its NEXT line names."
# A mistyped name shares no whole token: this many leading characters still
# name the skills near it.
NEAR_PREFIX = 4
# Purpose namespaces after z-. A combo prefers distinct matched tokens, not
# distinct families, so a same-family set (gsap-react + animate + choreograph)
# still combines; family() labels the namespaces a skill can live in.
FAMILIES = ("game-design", "game-dev", "psychology", "vercel", "video", "ui")
COMBO_MAX = 3
COMBO_FLOOR = 0.08
# Words too generic to identify a distinct question in the combo step: they
# match many descriptions, so a second skill must bring a more specific token.
# Ranking keeps them; only combo marginal value ignores them.
COMBO_GENERIC = frozenset((
    "page", "pages", "menu", "menus", "command", "commands", "style", "styles",
    "theme", "themes", "layout", "layouts", "screen", "screens", "ui", "ux", "app",
    "web", "site", "sites", "component", "components", "design", "designs", "user",
    "users", "system", "systems", "content", "text", "data", "file", "files",
    "build", "make", "create", "write", "review", "audit", "fix",
))

# Function words, folded the way a request is. Request side only: they say how
# a sentence hangs together, never which skill it needs, and a short Vietnamese
# one (co, gi, do, lam) is rare enough in English frontmatter to score high.
STOPWORDS = frozenset((
    "va", "cua", "cac", "cai", "cho", "voi", "de", "khi", "den", "tu", "nen", "the", "nay",
    "mot", "tat", "muon", "lam", "goi", "nhieu", "cung", "luc", "viec", "kha", "co", "gi",
    "do", "la", "chi", "dung", "em", "anh", "toi", "ta", "no", "ho", "ky", "nhung", "ma", "hoac",
    "neu", "thi", "deu", "duoc", "dang", "se", "da", "chua", "roi", "kia", "tro", "xuong",
    "ve", "sau", "truoc", "giua", "ngoai", "trong", "tren", "duoi", "vao", "ra", "nao",
    "and", "or", "the", "to", "for", "of", "in", "on", "at", "by", "as", "is", "are", "be",
    "with", "that", "this", "it", "from", "when", "how", "what", "we", "you", "your", "my",
    "our", "me", "please", "can", "could", "should", "would", "will", "into", "out", "up",
    "down", "about", "all", "any", "not", "but", "if", "then", "than", "so",
))


def default_roots():
    """The root holding this skill's own folder, then the harness skill dirs.

    Existing directories only. A path that is another one through a symlink is
    dropped (deduplicated by realpath); the own root stays first.
    """
    roots = [OWN_ROOT] + [os.path.expanduser(path) for path in OTHER_ROOTS]
    kept, seen = [], set()
    for root in roots:
        if not os.path.isdir(root):
            continue
        real = os.path.realpath(root)
        if real not in seen:
            seen.add(real)
            kept.append(root)
    return kept


def _value(parts):
    """Value lines stripped and joined with one space; a leading block indicator
    and one pair of surrounding quotes are dropped."""
    parts = [part.strip() for part in parts]
    value = parts[0] if parts else ""
    for block in BLOCK_INDICATORS:
        if value.startswith(block):
            value = value[len(block):].strip()
            break
    value = " ".join([value] + parts[1:]).strip()
    if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1].strip()
    return value


def read_frontmatter(path):
    """name, description, when_to_use and user_only from a SKILL.md frontmatter.

    The file must open with a --- line and the block ends at the next line
    that is exactly ---. A top-level `key: value` line owns every indented
    line under it. user_only is True only for disable-model-invocation: true.
    An unreadable file or no block: empty strings and False.
    """
    found = {"name": "", "description": "", "when_to_use": "", "user_only": False}
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            lines = fh.read().split("\n")
    except OSError:
        return found
    if not lines or lines[0].strip() != "---":
        return found
    parts, key = {}, None
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if line[:1] in (" ", "\t"):
            if key is not None:
                parts[key].append(line.strip())
            continue
        if not line.strip():
            continue
        match = FRONT_KEY.match(line)
        key = match.group(1) if match else None
        if key is not None:
            parts[key] = [match.group(2)]
    else:
        return found
    for field in ("name", "description", "when_to_use"):
        found[field] = _value(parts.get(field, []))
    found["user_only"] = _value(
        parts.get("disable-model-invocation", [])).lower() == "true"
    return found


def catalog(root=None):
    """The sibling z-* skills under root, or under the default roots, sorted by name.

    Only a direct z-* folder holding a SKILL.md counts, and this skill is left
    out. catalog() scans the default roots in order and the first folder of a
    name wins. Entry: name, path, root, description, when, kind and user_only.
    kind is engine when the name is in handoff.SKILLS, else lens.
    """
    roots = [root] if root is not None else default_roots()
    entries, seen = [], set()
    for one in roots:
        base = os.path.abspath(one)
        try:
            folders = sorted(os.listdir(base))
        except OSError:
            continue
        for name in folders:
            path = os.path.join(base, name, "SKILL.md")
            if (name in seen or name == SELF or not name.startswith("z-")
                    or not os.path.isfile(path)):
                continue
            seen.add(name)
            meta = read_frontmatter(path)
            entries.append({
                "name": name,
                "path": path,
                "root": base,
                "description": meta["description"],
                "when": meta["when_to_use"],
                "kind": "engine" if name in handoff.SKILLS else "lens",
                "user_only": meta["user_only"],
            })
    entries.sort(key=lambda entry: entry["name"])
    return entries


def tokens(text):
    """Lowercase ascii word tokens, diacritics folded; one-character tokens drop."""
    return [token for token in WORD.findall(handoff.fold_ascii(text or "")) if len(token) > 1]


def _wanted(request):
    """The request's content tokens plus every adjacent pair joined with no
    separator.

    Only a request gets the pairs: "neo brutalism" and "neo-brutalism" both
    try neobrutalism, the one name token of z-ui-neobrutalism. Catalog text is
    never pair-joined, and function words are dropped here, not there.
    """
    found = [token for token in tokens(request) if token not in STOPWORDS]
    return sorted(set(found + [a + b for a, b in zip(found, found[1:])]))


def _text(entry, key):
    text = entry.get(key) or ""
    if key == "name":
        return text[2:] if text.startswith("z-") else text
    return text


def _fields(entry):
    """[(field, tokens, weight)]: a request token scores at the first field that holds it."""
    return [(field, set(tokens(_text(entry, key))), weight) for field, key, weight in FIELDS]


def family(name):
    """The purpose namespace of a catalog name (ui, game-design, ...), or core."""
    bare = name[2:] if name.startswith("z-") else name
    for prefix in FAMILIES:
        if bare == prefix or bare.startswith(prefix + "-"):
            return prefix
    return "core"


def _mentioned(folded, name):
    """True when the folded request holds the skill name as a whole word."""
    if not name:
        return False
    return re.search(r"(?<![a-z0-9-])%s(?![a-z0-9-])" % re.escape(name), folded) is not None


def _rank_all(request, entries):
    """Every scored row paired with the request tokens it matched, best first.

    idf(t) is 1 + ln(N / df(t)); df counts the entries holding t in any field.
    A mention (the entry name as a whole word in the request) sorts first, then
    the score, then the name. Entries with no score are dropped. Row: name,
    score, why, mention, kind, user_only, path and root. why is mention, or up
    to six field:token pairs with the biggest contribution first.
    """
    entries = list(entries)
    fields = [_fields(entry) for entry in entries]
    wanted = _wanted(request)
    df = dict((token, sum(1 for entry in fields
                          if any(token in held for _field, held, _weight in entry)))
              for token in wanted)
    folded = handoff.fold_ascii(request or "")
    rows = []
    for entry, entry_fields in zip(entries, fields):
        score, hits, token_scores = 0.0, [], {}
        for token in wanted:
            if not df[token]:
                continue
            weight_idf = 1 + math.log(len(entries) / df[token])
            for order, (field, held, weight) in enumerate(entry_fields):
                if token in held:
                    score += weight * weight_idf
                    token_scores[token] = weight * weight_idf
                    hits.append((-weight * weight_idf, order, "%s:%s" % (field, token)))
                    break
        if score <= 0:
            continue
        name = entry.get("name") or ""
        mention = _mentioned(folded, name)
        rows.append(({
            "name": name,
            "score": score,
            "why": "mention" if mention else " ".join(hit[2] for hit in sorted(hits)[:6]),
            "mention": mention,
            "kind": entry.get("kind", "lens"),
            "user_only": bool(entry.get("user_only")),
            "path": entry.get("path", ""),
            "root": entry.get("root", ""),
        }, token_scores))
    rows.sort(key=lambda item: (not item[0]["mention"], -item[0]["score"], item[0]["name"]))
    return rows


def rank(request, entries, limit=6):
    """Entries scored against the request, best first, at most limit rows."""
    if limit <= 0:
        return []
    return [row for row, _scores in _rank_all(request, entries)][:limit]


def combo(detailed, limit=COMBO_MAX):
    """Up to limit skill names from _rank_all rows, one question per slot.

    The highest-ranked row that can run leads (a user-only skill only with a
    mention). Each next row is the one whose matched tokens not yet covered
    carry the largest weight: value = sum of contribution of new tokens. So a
    specialist on one rare token beats a generalist whose only new match is a
    common word. A row must score at least COMBO_FLOOR of the leader. The
    result is the suggested `call --to` list.
    """
    if not detailed or limit <= 0:
        return []
    pool = [(row, scores) for row, scores in detailed
            if not row["user_only"] or row["mention"]]
    if not pool:
        return []
    top = pool[0][0]["score"]
    chosen = [pool[0][0]["name"]]
    covered = set(pool[0][1])
    while len(chosen) < limit:
        best = None
        for row, scores in pool:
            if row["name"] in chosen or row["score"] < top * COMBO_FLOOR:
                continue
            marginal = sum(value for token, value in scores.items()
                           if token not in covered and token not in COMBO_GENERIC)
            if marginal <= 0:
                continue
            if best is None or marginal > best[0]:
                best = (marginal, row, scores)
        if best is None:
            break
        _marginal, row, scores = best
        chosen.append(row["name"])
        covered |= set(scores)
    return chosen


def _roots(root):
    """The roots a run scans, absolute, as they are printed."""
    return [os.path.abspath(root)] if root is not None else default_roots()


def _pick(args, request):
    roots = _roots(args.root)
    entries = catalog(args.root)
    detailed = _rank_all(request, entries)
    rows = [row for row, _matched in detailed[:args.max]]
    chosen = combo(detailed)
    at_root = " --root %s" % roots[0] if args.root is not None else ""
    print("CATALOG %d skills under %s" % (len(entries), ", ".join(roots)))
    for row in rows:
        print("CANDIDATE %s score=%.2f kind=%s invoke=%s why=%s"
              % (row["name"], row["score"], row["kind"],
                 "user" if row["user_only"] else "model", row["why"]))
    if not rows:
        print("CANDIDATE none")
    print("COMBO: %s" % (",".join(chosen) if chosen else "none"))
    if rows:
        nxt = ("pick is a shortlist, not a verdict: COMBO names up to three candidates "
               "covering different parts of the request (adjust it when a why repeats "
               "another part), then run python3 %s call --to <name,name>%s [--why TEXT] "
               "on this same request; one call takes several skills. invoke=user marks a "
               "skill the model may not load unless the request names it."
               % (SKILLS_PY, at_root))
    else:
        nxt = ("no sibling skill scored above zero: brainstorm without a lens, or call a "
               "skill by hand when the request asks for it, python3 %s call --to <name>%s."
               % (SKILLS_PY, at_root))
    print("NEXT: %s" % nxt)
    print("RESULT pick n=%d" % len(rows))
    return 0


def _split_names(text):
    """The --to list: split on commas and whitespace; $, @, / and backticks stripped;
    lowercased; duplicates dropped; order kept."""
    names = []
    for part in re.split(r"[,\s]+", text or ""):
        name = part.strip("$@`/").lower()
        if name and name not in names:
            names.append(name)
    return names


def _resolve_name(name, entries):
    """The catalog name for a listed name: exact, or with the z- prefix added
    (animate -> z-ui-animate). A miss keeps the name as given for the FAIL line."""
    if name == SELF or name in entries:
        return name
    prefixed = "z-" + name
    if prefixed == SELF or prefixed in entries:
        return prefixed
    return name


def _lens_block(entry):
    """A lens skill: the brief a lane subagent gets as its prompt.

    The brackets stay for the caller. Root there is the user's repo root.
    """
    name, path, root = entry["name"], entry["path"], entry["root"]
    return "\n".join((
        "SKILL %s" % name,
        "PATH %s" % path,
        "ROOT %s" % root,
        "KIND lens",
        "PROMPT:",
        "Skill: %s. Skill file: %s. Cite it as %s/<file>:<line> (SKILL.md or a "
        "reference file it names), relative to %s." % (name, path, name, root),
        "Task: [ONE LINE]. Root: [ROOT]. Today: [DATE].",
        "Slice: [SLICE]. Siblings cover (stay out): [SIBLINGS].",
        "Deadline: [the stall on the LANES line; at it, stop and return the partial "
        "brief plus what is missing].",
        "Question: [ONE precise question]",
    ))


def _engine_block(entry, why):
    """An engine skill: the hand-off, never a lane."""
    return "\n".join((
        "SKILL %s" % entry["name"],
        "PATH %s" % entry["path"],
        "KIND engine",
        "NEXT: HANDOFF: an engine skill owns a procedure and its state, so it never runs "
        "in a lane. Run python3 %s call --self %s --to %s --why \"%s\" and follow its NEXT. "
        "It counts toward the %d-skill chain."
        % (HANDOFF_PY, SELF, entry["name"], why, handoff.MAX_CHAIN),
    ))


def _next_line(request, mode, root):
    """The binding NEXT line: how the lens skills are loaded under this pace."""
    if not (request or "").strip():
        # pace_of("") is full, which under FAST would read as PACE fast: a guess.
        return ("NEXT: %sthe request was not on stdin, so the pace is unknown. Under SLOW or "
                "PACE full dispatch one Agent call per LENS block (subagent_type "
                "z-skill-lane); under PACE fast name each PATH in the context of the "
                "dev-team/plan.md slice that needs it; under PACE direct or short Read every "
                "PATH in ONE message. Pass the request on stdin next time. %s"
                % (LEAD, ENGINE_RULE))
    pace = handoff.pace_of(request)
    if pace != "full":
        return ("NEXT: %sPACE direct or short: Read every PATH in ONE message and apply "
                "them one after the other. %s" % (LEAD, ENGINE_RULE))
    if mode != "slow":
        return ("NEXT: %sPACE fast: name each PATH in the context of the dev-team/plan.md "
                "slice that needs it. %s" % (LEAD, ENGINE_RULE))
    stall = handoff.lane_policy(mode)[1]
    return ("NEXT: %sSLOW or PACE full: one Agent call per LENS block, subagent_type "
            "z-skill-lane (not installed: Explore, with agents/z-skill-lane.md read once "
            "and pasted ahead of the prompt), prompt = PROMPT with the brackets filled, "
            "plus the WATCH sleep, then run python3 %s cites --root %s on the FINDINGS "
            "lines before any rule enters the draft. %s %s Do not load a lens skill on "
            "the main thread under SLOW or PACE full."
            % (LEAD, CHECK_PY, root, handoff.watch_line(stall), ENGINE_RULE))


def _call(args, request, names):
    mode = handoff.brainstorm_mode() or "fast"
    cap = args.cap or handoff.lane_policy(mode)[0]
    # Quoted on the hand-off line, so the printed command copies as one argument;
    # a double quote inside it would end that argument.
    why = (handoff.one_line(args.why) or DEFAULT_WHY).replace('"', "'")
    roots = _roots(args.root)
    entries = dict((entry["name"], entry) for entry in catalog(args.root))
    folded = handoff.fold_ascii(request or "")
    lanes, engines, skipped, failed = [], 0, 0, 0
    seen = set()
    for raw in names:
        name = _resolve_name(raw, entries)
        if name in seen:
            continue
        seen.add(name)
        entry = entries.get(name)
        if name == SELF:
            skipped += 1
            print("SKIP %s: this skill owns the run" % name)
        elif entry is None:
            failed += 1
            near = [row["name"] for row in rank(name, list(entries.values()), 3)]
            if not near and len(name) >= NEAR_PREFIX:
                probe = name if name.startswith("z-") else "z-" + name
                near = [other for other in sorted(entries)
                        if other.startswith(probe[:NEAR_PREFIX])][:3]
            print("FAIL %s: not a z-* skill under %s" % (name, ", ".join(roots)))
            print("NEAR: %s" % (" ".join(near) or "none"))
        elif entry["user_only"] and not _mentioned(folded, name):
            skipped += 1
            print("SKIP %s: user-only (disable-model-invocation); it runs only when the "
                  "request on stdin names it" % name)
        elif entry["kind"] == "engine":
            engines += 1
            print(_engine_block(entry, why))
        else:
            lanes.append(entry)
            print(_lens_block(entry))
    for start in range(0, len(lanes), cap):
        print("WAVE %d: %s" % (start // cap + 1, " ".join(
            entry["name"] for entry in lanes[start:start + cap])))
    # The stall the Deadline bracket names is on the prelude's LANES line, so
    # call prints none of its own: there is nothing here to dispatch behind.
    root = lanes[0]["root"] if lanes else roots[0]
    print(_next_line(request, mode, root))
    action = "stay" if not lanes and not engines else "lanes"
    print("RESULT call action=%s n=%d engine=%d skipped=%d failed=%d"
          % (action, len(lanes), engines, skipped, failed))
    return 0


def _positive(text):
    """argparse type: a positive integer, written in digits."""
    if not re.fullmatch(r"[0-9]+", text) or int(text) < 1:
        raise argparse.ArgumentTypeError("%s is not a positive integer" % text)
    return int(text)


def _parser():
    parser = argparse.ArgumentParser(
        prog="skills.py", description="Pick and call the sibling z-* skills.")
    commands = parser.add_subparsers(dest="command", metavar="{pick,call}", required=True)
    pick = commands.add_parser("pick", help="rank the sibling skills against the request")
    pick.add_argument("--root", help="one skills root instead of the default roots")
    pick.add_argument("--max", type=_positive, default=6, metavar="N",
                      help="candidates to print (default 6)")
    call = commands.add_parser("call", help="print one brief per skill named in --to")
    call.add_argument("--to", help="skill names, comma separated")
    call.add_argument("--root", help="one skills root instead of the default roots")
    call.add_argument("--cap", type=_positive, metavar="N",
                      help="lens skills per wave (default: the lane policy of the mode)")
    call.add_argument("--why", default="", help="the reason given to an engine skill")
    return parser


def main(argv=None):
    args = _parser().parse_args(sys.argv[1:] if argv is None else argv)
    if args.command == "pick":
        return _pick(args, sys.stdin.read())
    names = _split_names(args.to)
    if not names:
        print("skills.py: call needs --to NAME[,NAME...]", file=sys.stderr)
        return 2
    return _call(args, sys.stdin.read(), names)


if __name__ == "__main__":
    sys.exit(main())
