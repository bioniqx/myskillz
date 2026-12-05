"""Spec 2026-11-25: every bundled path a skill names in prose must exist.

A skill body that points at a missing reference file, script or agent is a
broken reference: the reader loads nothing and the step silently degrades.
The scanner is exercised on a temporary fixture first, then run over the tree."""
import os
import re
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
SKILLS = sorted(name for name in os.listdir(ROOT)
                if name.startswith("z-") and os.path.isfile(os.path.join(ROOT, name, "SKILL.md"))
                and "video" not in name)
REFERENCE = re.compile(
    r"(?<![A-Za-z0-9_./-])((?:z-[a-z-]+/)?(?:scripts|references|agents|commands)/[A-Za-z0-9_.\-/]+[A-Za-z0-9_])")


# The only file kinds a skill bundle ships. Any other extension in prose is
# an example file the reader creates (a Steam .vdf build script, a .json
# export), not a pointer at a bundled file.
BUNDLED_EXTENSIONS = (".md", ".py", ".sh")

_SKILL_DIR_INDEX = None


def _skill_dirs():
    """z-* skill directories in the tree by name: every dir holding a SKILL.md.

    Built once from ROOT; a line may name the owning skill in words and the
    path then resolves inside that skill, wherever it sits in the tree.
    """
    global _SKILL_DIR_INDEX
    if _SKILL_DIR_INDEX is None:
        found = {}
        for dirpath, dirnames, filenames in os.walk(ROOT):
            dirnames[:] = [d for d in dirnames
                           if d not in ("__pycache__", "node_modules", ".git")]
            if "SKILL.md" in filenames and os.path.basename(dirpath).startswith("z-"):
                found.setdefault(os.path.basename(dirpath), []).append(dirpath)
        _SKILL_DIR_INDEX = found
    return _SKILL_DIR_INDEX


def _exists_in_named_skill(text, path):
    """True when a z-skill the text names in words owns `path`.

    "This mirrors `z-a-b`'s `references/x.md`" names the owning skill in
    prose; the reference regex cannot tie the possessive to the path, so the
    named skill's own directory is checked explicitly. A path that exists
    nowhere still fails.
    """
    for name in sorted(set(re.findall(r"\bz-[a-z0-9][a-z0-9-]*\b", text))):
        for base in _skill_dirs().get(name, ()):
            if os.path.exists(os.path.join(base, path)):
                return True
    return False


def missing_references(skill_root, text):
    """Paths named in `text` that do not exist under `skill_root`, under a
    z-skill the text names in words, or under the repository root when the
    path names another skill. A bare word pair whose last word has no file
    extension (`agents/hooks,`) is prose, not a path, and so is a path whose
    kind the bundle never ships (see BUNDLED_EXTENSIONS)."""
    missing = []
    for match in REFERENCE.finditer(text):
        path = match.group(1)
        if not path.rsplit("/", 1)[-1].endswith(BUNDLED_EXTENSIONS):
            continue
        base = ROOT if path.startswith("z-") else skill_root
        if os.path.exists(os.path.join(base, path)):
            continue
        if not path.startswith("z-") and _exists_in_named_skill(text, path):
            continue
        missing.append(path)
    return missing


def nearest_skill_root(path):
    """The nearest enclosing directory of `path` that holds a SKILL.md.

    A top-level skill file resolves against the top-level skill dir, exactly
    as before; a nested sub-skill (z-awesome-gamedev/skills/<engine>/z-.../)
    resolves its own relative paths from its own SKILL.md directory.
    """
    start = os.path.dirname(os.path.abspath(path))
    base = start
    while True:
        if os.path.isfile(os.path.join(base, "SKILL.md")):
            return base
        parent = os.path.dirname(base)
        if parent == base:
            return start
        base = parent


def file_references_broken(root, path):
    """Report lines for the prose paths in the file at `path` that do not exist.

    Relative paths resolve against the file's nearest enclosing SKILL.md
    directory; z-...-prefixed paths resolve from `root`, as before. The two
    contributor-facing format files name placeholder paths ("For X, read
    `references/x.md`", the template's `___` slots), not bundled pointers,
    so they are not scanned.
    """
    if os.path.basename(path) in ("SKILL-FORMAT.md", "SKILL.template.md"):
        return []
    broken = []
    skill_root = nearest_skill_root(path)
    with open(path, encoding="utf-8") as fh:
        for line_number, line in enumerate(fh.read().splitlines(), 1):
            for missing in missing_references(skill_root, line):
                broken.append(
                    "%s:%d %s" % (os.path.relpath(path, root), line_number, missing))
    return broken


class ScannerTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.skill = os.path.join(self._tmp.name, "z-sample")

    def _write(self, rel):
        path = os.path.join(self.skill, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("x")

    def test_an_existing_path_is_not_reported(self):
        self._write("references/rules.md")
        self.assertEqual(missing_references(self.skill, "Read `references/rules.md` first."), [])

    def test_a_broken_reference_is_reported_even_before_a_comma(self):
        # Only a word pair without an extension may hide behind the comma rule.
        self._write("references/rules.md")
        text = "Read references/missing.md, then references/other.py."
        self.assertEqual(missing_references(self.skill, text),
                         ["references/missing.md", "references/other.py"])

    def test_a_bare_word_pair_before_a_comma_is_prose(self):
        text = "After it installs or changes agents/hooks, tell the user."
        self.assertEqual(missing_references(self.skill, text), [])

    def test_another_skill_is_resolved_from_the_repository_root(self):
        present = "Run `z-writing-plans/scripts/plan_tool.py doctor`."
        self.assertEqual(missing_references(self.skill, present), [])
        absent = "Run `z-no-such-skill/scripts/tool.py doctor`."
        self.assertEqual(missing_references(self.skill, absent),
                         ["z-no-such-skill/scripts/tool.py"])

    def test_an_empty_text_reports_nothing(self):
        self.assertEqual(missing_references(self.skill, ""), [])

    def test_a_nested_sub_skill_resolves_against_its_own_root(self):
        # Engine sub-skills live at <skill>/skills/<engine>/z-... and own a
        # SKILL.md, so their relative paths resolve from their own directory,
        # not from the top-level skill root.
        sub = os.path.join(self.skill, "skills", "godot", "z-sample-godot-core")
        os.makedirs(os.path.join(sub, "references"))
        with open(os.path.join(sub, "SKILL.md"), "w", encoding="utf-8") as fh:
            fh.write("x")
        with open(os.path.join(sub, "references", "tileset.md"), "w", encoding="utf-8") as fh:
            fh.write("x")
        prose = os.path.join(sub, "references", "guide.md")
        with open(prose, "w", encoding="utf-8") as fh:
            fh.write("Read references/tileset.md first.\n")
        self.assertEqual(file_references_broken(self._tmp.name, prose), [])
        with open(prose, "a", encoding="utf-8") as fh:
            fh.write("Then read references/gone.md.\n")
        self.assertEqual(
            file_references_broken(self._tmp.name, prose),
            ["%s:2 references/gone.md" % os.path.relpath(prose, self._tmp.name)])

    def test_a_bare_word_pair_is_prose_even_before_a_period(self):
        # "attack scripts/physics/allocations" names a topic, not a file.
        text = "Attack scripts/physics/allocations. Fix the biggest cost."
        self.assertEqual(missing_references(self.skill, text), [])

    def test_only_bundled_file_kinds_are_checked(self):
        # The bundle ships .md/.py/.sh; a .vdf or .json path in prose names a
        # file the reader creates, so it can never be a broken bundled pointer.
        text = ("Caption - `scripts/app_build_1000.vdf` and "
                "`references/summary.json` are the reader's own files, "
                "while `scripts/tool.sh` ships.")
        self.assertEqual(missing_references(self.skill, text), ["scripts/tool.sh"])

    def test_a_path_a_named_skill_owns_resolves_inside_that_skill(self):
        present = "This mirrors `z-writing-plans`'s `scripts/plan_tool.py`."
        self.assertEqual(missing_references(self.skill, present), [])
        absent = "This mirrors `z-writing-plans`'s `scripts/nope.py`."
        self.assertEqual(missing_references(self.skill, absent), ["scripts/nope.py"])

    def test_the_format_docs_name_placeholders_not_bundled_paths(self):
        meta = os.path.join(self._tmp.name, "SKILL-FORMAT.md")
        with open(meta, "w", encoding="utf-8") as fh:
            fh.write("Point to `references/x.md` for depth.\n")
        self.assertEqual(file_references_broken(self._tmp.name, meta), [])
        template = os.path.join(self._tmp.name, "SKILL.template.md")
        with open(template, "w", encoding="utf-8") as fh:
            fh.write("- For ___, read `references/___.md`.\n")
        self.assertEqual(file_references_broken(self._tmp.name, template), [])


class TreeTests(unittest.TestCase):
    def _prose_files(self, skill):
        for dirpath, dirnames, filenames in os.walk(os.path.join(ROOT, skill)):
            dirnames[:] = [d for d in dirnames if d != "__pycache__"]
            for filename in filenames:
                if filename.endswith(".md"):
                    yield os.path.join(dirpath, filename)

    def test_every_skill_prose_file_names_only_existing_paths(self):
        broken = []
        for skill in SKILLS:
            for path in self._prose_files(skill):
                broken.extend(file_references_broken(ROOT, path))
        self.assertEqual(broken, [], "\n".join(broken))


if __name__ == "__main__":
    unittest.main()
