"""skills.py picks the sibling skills a request needs and prints one brief per lens."""
import io
import math
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.realpath(os.path.join(HERE, "..", "..", "z-brainstorming", "scripts"))
sys.path.insert(0, SCRIPTS)
import handoff  # noqa: E402
import skills  # noqa: E402

MODULE_DIR = os.path.dirname(os.path.abspath(skills.__file__))
HANDOFF_PY = os.path.join(MODULE_DIR, "handoff.py")
CHECK_PY = os.path.join(MODULE_DIR, "check.py")

# One request per pace the classifier knows.
FULL = "redesign the checkout flow across the whole repo"
SHORT = "add an export flag to the api"
DIRECT = "fix the typo in README.md"

EMPTY_FRONT = {"name": "", "description": "", "when_to_use": "", "user_only": False}
CANDIDATE = re.compile(
    r"^CANDIDATE (z-[a-z0-9-]+) score=(\d+\.\d{2}) kind=(lens|engine) "
    r"invoke=(model|user) why=(\S.*)$")


def skill_md(name, description, when="", extra=""):
    return "---\nname: %s\ndescription: %s\nwhen_to_use: %s\n%s---\nbody\n" % (
        name, description, when, extra)


# A fake skills root: four lens skills and one the model may not load.
PALETTE = {
    "z-alpha": skill_md("z-alpha", "Alpha keeps the ledger of cited facts",
                        "use for fact ledgers"),
    "z-beta": skill_md("z-beta", "Beta draws the color palette", "use for color palettes"),
    "z-gamma": skill_md("z-gamma", "Gamma audits accessibility", "use for accessibility audits"),
    "z-delta": skill_md("z-delta", "Delta writes release notes", "use for release notes"),
    "z-locked": skill_md("z-locked", "Locked helper", "use when the user asks",
                         "disable-model-invocation: true\n"),
}


def make_skill(base, folder, text):
    path = os.path.join(base, folder, "SKILL.md")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return path


def make_root(base, folders):
    """A fake skills root from {folder: SKILL.md text}; None leaves the folder empty."""
    for folder, text in folders.items():
        if text is None:
            os.makedirs(os.path.join(base, folder), exist_ok=True)
        else:
            make_skill(base, folder, text)
    return base


def lines_starting(out, prefix):
    return [line for line in out.splitlines() if line.startswith(prefix)]


def block(out, name):
    """The lines of one block: from `SKILL <name>` to the next block or summary line."""
    lines = out.splitlines()
    start = lines.index("SKILL %s" % name)
    end = start + 1
    while end < len(lines) and not lines[end].startswith(
            ("SKILL ", "WAVE ", "NEXT: one skill", "RESULT ", "SKIP ", "FAIL ")):
        end += 1
    return lines[start:end]


class _In(object):
    def __init__(self, text):
        self.text = text

    def read(self):
        return self.text


class RootCase(unittest.TestCase):
    """A fake skills root on disk; the real catalog is never read."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="skills-")
        self.addCleanup(tmp.cleanup)
        self.root = os.path.abspath(tmp.name)
        make_root(self.root, PALETTE)

    def cli(self, args, stdin="", mode=""):
        """skills.main with stdin, stdout and stderr swapped: (exit code, stdout)."""
        old = sys.stdin, sys.stdout, sys.stderr
        buf = io.StringIO()
        sys.stdin, sys.stdout, sys.stderr = _In(stdin), buf, io.StringIO()
        try:
            with mock.patch.object(handoff, "brainstorm_mode", return_value=mode):
                rc = skills.main(args)
        except SystemExit as exc:
            rc = exc.code
        finally:
            sys.stdin, sys.stdout, sys.stderr = old
        return rc, buf.getvalue()


class FrontmatterTests(RootCase):
    def read(self, text):
        return skills.read_frontmatter(make_skill(self.root, "z-sample", text))

    def test_a_quoted_value_and_a_block_scalar_are_read(self):
        got = self.read('---\n'
                        'name: "z-sample"\n'
                        'description: "One line, quoted."\n'
                        'when_to_use: >-\n'
                        '  First line here\n'
                        '  second line\n'
                        '---\n'
                        'body: not frontmatter\n')
        self.assertEqual(got, {"name": "z-sample", "description": "One line, quoted.",
                               "when_to_use": "First line here second line",
                               "user_only": False})

    def test_an_indented_plain_multi_line_value_is_joined_with_one_space(self):
        got = self.read("---\nname: 'z-sample'\n"
                       "description: use for palettes\n"
                       "  and for tokens\n"
                       "---\n")
        self.assertEqual((got["name"], got["description"]),
                         ("z-sample", "use for palettes and for tokens"))

    def test_every_block_indicator_is_dropped_from_a_value(self):
        for indicator in (">", ">-", "|", "|-"):
            with self.subTest(indicator=indicator):
                folded = "---\ndescription: %s\n  folded text\n---\n" % indicator
                inline = "---\ndescription: %s folded text\n---\n" % indicator
                self.assertEqual(self.read(folded)["description"], "folded text")
                self.assertEqual(self.read(inline)["description"], "folded text")

    def test_user_only_is_true_only_for_disable_model_invocation_true(self):
        for value, expected in (("true", True), ("false", False)):
            with self.subTest(value=value):
                text = "---\ndisable-model-invocation: %s\n---\n" % value
                self.assertIs(self.read(text)["user_only"], expected)
        bare = self.read("---\nname: z-sample\n---\n")
        self.assertEqual((bare["user_only"], bare["description"]), (False, ""))

    def test_an_unreadable_file_or_a_missing_block_returns_empty(self):
        self.assertEqual(skills.read_frontmatter(os.path.join(self.root, "nope", "SKILL.md")),
                         EMPTY_FRONT)
        self.assertEqual(skills.read_frontmatter(self.root), EMPTY_FRONT)
        for text in ("---\nname: z-sample\ndescription: never closed\n",
                     "body\n---\nname: z-sample\n---\n"):
            with self.subTest(text=text):
                self.assertEqual(self.read(text), EMPTY_FRONT)


class TokensTests(unittest.TestCase):
    def test_tokens_fold_diacritics_and_drop_one_character_tokens(self):
        self.assertEqual(skills.tokens("Xin ch\u00e0o, th\u1eed n\u00f3! a I 1"),
                         ["xin", "chao", "thu", "no"])
        self.assertEqual(skills.tokens("\u0110i t\u00ecm ki\u1ebfm"), ["di", "tim", "kiem"])
        self.assertEqual(skills.tokens(None), [])
        self.assertEqual(skills.tokens(""), [])


class CatalogTests(RootCase):
    def test_only_z_folders_with_a_skill_md_are_listed_sorted_without_self(self):
        root = make_root(os.path.join(self.root, "catalog"), {
            "z-gamma": "no frontmatter here\n",
            "z-beta": skill_md("z-beta", "Beta draws the color palette", "use for color palettes"),
            # the folder is the identity: the frontmatter name differs
            "z-alpha": skill_md("z-renamed", "Alpha keeps the ledger", "use for fact ledgers"),
            "z-brainstorming": skill_md("z-brainstorming", "self", "self"),
            "plain": skill_md("plain", "not a z skill", "no"),
            "z-empty": None,
            os.path.join("z-nested", "z-inner"): skill_md("z-inner", "nested", "nested"),
        })
        with mock.patch.object(handoff, "SKILLS", ("z-alpha", "z-brainstorming")):
            entries = skills.catalog(root)
        self.assertEqual([entry["name"] for entry in entries], ["z-alpha", "z-beta", "z-gamma"])
        alpha = entries[0]
        self.assertEqual(sorted(alpha),
                         ["description", "kind", "name", "path", "root", "user_only", "when"])
        self.assertEqual(alpha["path"], os.path.join(root, "z-alpha", "SKILL.md"))
        self.assertTrue(os.path.isfile(alpha["path"]), alpha["path"])
        self.assertEqual((alpha["root"], alpha["kind"], alpha["user_only"]),
                         (root, "engine", False))
        self.assertEqual((alpha["description"], alpha["when"]),
                         ("Alpha keeps the ledger", "use for fact ledgers"))
        self.assertEqual((entries[1]["kind"], entries[1]["path"]),
                         ("lens", os.path.join(root, "z-beta", "SKILL.md")))
        self.assertEqual((entries[2]["description"], entries[2]["when"]), ("", ""))

    def test_a_user_only_skill_is_flagged_and_a_missing_root_is_empty(self):
        entries = skills.catalog(self.root)
        self.assertEqual([entry["name"] for entry in entries],
                         ["z-alpha", "z-beta", "z-delta", "z-gamma", "z-locked"])
        locked = entries.pop()
        self.assertIs(locked["user_only"], True)
        self.assertTrue(all(entry["user_only"] is False for entry in entries))
        self.assertEqual(skills.catalog(os.path.join(self.root, "nope")), [])

    def test_without_a_root_the_default_roots_are_scanned_in_order(self):
        first = make_root(os.path.join(self.root, "first"), {
            "z-alpha": skill_md("z-alpha", "first copy", "first when"),
            "z-shared": skill_md("z-shared", "shared", "shared")})
        second = make_root(os.path.join(self.root, "second"), {
            "z-alpha": skill_md("z-alpha", "second copy", "second when"),
            "z-beta": skill_md("z-beta", "beta", "beta")})
        with mock.patch.object(skills, "default_roots", return_value=[first, second]):
            entries = skills.catalog()
        self.assertEqual([entry["name"] for entry in entries],
                         ["z-alpha", "z-beta", "z-shared"])
        self.assertEqual((entries[0]["root"], entries[0]["description"]),
                         (first, "first copy"))

    def test_default_roots_puts_the_parent_of_the_own_skill_folder_first(self):
        scripts = os.path.dirname(os.path.abspath(skills.__file__))
        # three dirnames from __file__: scripts/, then this skill's folder, then its parent
        own = os.path.dirname(os.path.dirname(scripts))
        home = os.path.join(self.root, "home")
        user = os.path.join(home, ".zcode", "skills")
        agents = os.path.join(home, ".agents", "skills")
        with mock.patch.object(os.path, "expanduser", lambda text: text.replace("~", home)):
            with mock.patch.object(os.path, "isdir", lambda path: path in (own, user, agents)):
                roots = skills.default_roots()
        self.assertEqual(roots, [own, user, agents])
        # scripts/ sits one level below the own skill folder, which sits in the own root
        self.assertEqual(os.path.basename(os.path.dirname(scripts)), "z-brainstorming")
        self.assertEqual(os.path.dirname(os.path.dirname(scripts)), roots[0])
        with mock.patch.object(os.path, "expanduser", lambda text: text.replace("~", home)):
            with mock.patch.object(os.path, "isdir", lambda path: path in (own, agents)):
                self.assertEqual(skills.default_roots(), [own, agents])


class RankTests(RootCase):
    def entries(self, folders):
        return skills.catalog(make_root(os.path.join(self.root, "rank"), folders))

    def test_a_skill_the_request_names_comes_first_with_why_mention(self):
        entries = skills.catalog(self.root)
        rows = skills.rank("use $z-gamma for the audit", entries)
        self.assertEqual(rows[0]["name"], "z-gamma")
        self.assertEqual((rows[0]["why"], rows[0]["mention"]), ("mention", True))
        self.assertTrue(all(row["mention"] is False for row in rows[1:]))
        self.assertEqual(rows[0]["path"], os.path.join(self.root, "z-gamma", "SKILL.md"))
        self.assertEqual((rows[0]["kind"], rows[0]["root"]), ("lens", self.root))
        self.assertEqual(sorted(rows[0]),
                         ["kind", "mention", "name", "path", "root", "score", "user_only", "why"])

    def test_a_name_that_is_not_a_whole_word_is_no_mention(self):
        entries = skills.catalog(self.root)
        self.assertEqual(skills.rank("see z-gammax only", entries), [])
        self.assertEqual(skills.rank("the z-alpha-x sketch", entries)[0]["mention"], False)
        self.assertEqual(skills.rank("d\u00f9ng $z-beta nh\u00e9", entries)[0]["name"], "z-beta")

    def test_rank_folds_vietnamese_diacritics(self):
        entries = self.entries({
            "z-ui-kit": skill_md("z-ui-kit", "kit",
                                 "Thi\u1ebft k\u1ebf giao di\u1ec7n cho s\u1ea3n ph\u1ea9m")})
        rows = skills.rank("Thiet ke giao dien", entries, 6)
        self.assertEqual([row["name"] for row in rows], ["z-ui-kit"])
        self.assertEqual(rows[0]["why"],
                         "when_to_use:dien when_to_use:giao when_to_use:ke when_to_use:thiet")

    def test_a_token_one_skill_holds_outscores_a_token_every_skill_holds(self):
        entries = self.entries({
            "z-alpha": skill_md("z-alpha", "design alpha", "rules"),
            "z-beta": skill_md("z-beta", "design palette", "rules"),
            "z-gamma": skill_md("z-gamma", "design gamma", "rules"),
        })
        rare = skills.rank("palette", entries, 9)[0]
        common = skills.rank("design", entries, 9)[0]
        self.assertEqual((rare["name"], rare["why"]), ("z-beta", "description:palette"))
        self.assertAlmostEqual(rare["score"], 1 + math.log(3))
        self.assertEqual(common["score"], 1.0)
        self.assertGreater(rare["score"], common["score"])
        rows = skills.rank("design palette", entries, 9)
        self.assertEqual([row["name"] for row in rows], ["z-beta", "z-alpha", "z-gamma"])
        self.assertEqual(rows[0]["why"], "description:palette description:design")
        self.assertAlmostEqual(rows[0]["score"], 2 + math.log(3))
        self.assertEqual([row["score"] for row in rows[1:]], [1.0, 1.0])
        self.assertEqual(skills.rank("nothing here", entries), [])

    def test_one_skill_scores_at_its_highest_field_and_keeps_six_pairs(self):
        entries = self.entries({
            "z-beta": skill_md("z-beta", "design palette aa bb cc dd ee ff gg hh", "design rules"),
        })
        top = skills.rank("design", entries, 9)[0]
        self.assertEqual((top["score"], top["why"]), (2.0, "when_to_use:design"))
        self.assertEqual(skills.rank("palette", entries, 9)[0]["score"], 1.0)
        named = skills.rank("beta", entries, 9)[0]
        self.assertEqual((named["score"], named["why"]), (3.0, "name:beta"))
        many = skills.rank("aa bb cc dd ee ff gg hh", entries, 9)[0]
        self.assertEqual(many["why"], "description:aa description:bb description:cc "
                                     "description:dd description:ee description:ff")

    def test_limit_keeps_the_best_rows_only(self):
        entries = self.entries({
            "z-alpha": skill_md("z-alpha", "design alpha", "rules"),
            "z-beta": skill_md("z-beta", "design palette", "rules"),
            "z-gamma": skill_md("z-gamma", "design gamma", "rules"),
        })
        self.assertEqual([row["name"] for row in skills.rank("design palette", entries, 2)],
                         ["z-beta", "z-alpha"])
        self.assertEqual(skills.rank("design palette", entries, 0), [])

    def test_a_split_compound_name_reaches_the_skill_by_its_name_token(self):
        entries = self.entries({
            "z-ui-neobrutalism": skill_md("z-ui-neobrutalism", "posters", "posters"),
            "z-brutal": skill_md("z-brutal", "brutalism web style", "web"),
        })
        for request in ("neo brutalism", "neo-brutalism"):
            with self.subTest(request=request):
                rows = skills.rank(request, entries)
                self.assertEqual([row["name"] for row in rows], ["z-ui-neobrutalism", "z-brutal"])
                self.assertEqual(rows[0]["why"], "name:neobrutalism")
                self.assertAlmostEqual(rows[0]["score"], 3 * (1 + math.log(2)))
                self.assertGreater(rows[0]["score"], rows[1]["score"])

    def test_the_catalog_side_is_never_pair_joined(self):
        entries = self.entries({
            "z-ui-neobrutalism": skill_md("z-ui-neobrutalism", "posters", "posters"),
            "z-split": skill_md("z-split", "neo brutalism posters", "posters"),
        })
        self.assertEqual(skills.tokens("neo brutalism"), ["neo", "brutalism"])
        self.assertEqual(skills.tokens("neo-brutalism"), ["neo", "brutalism"])
        rows = skills.rank("neobrutalism", entries)
        self.assertEqual([(row["name"], row["why"]) for row in rows],
                         [("z-ui-neobrutalism", "name:neobrutalism")])
        self.assertAlmostEqual(rows[0]["score"], 3 * (1 + math.log(2)))
        self.assertEqual([row["name"] for row in skills.rank("brutalism", entries)], ["z-split"])

    def test_function_words_never_score_a_skill(self):
        entries = self.entries({
            "z-alpha": skill_md("z-alpha", "co gi do lam", "cho vai tro"),
            "z-beta": skill_md("z-beta", "color palette", "release notes"),
        })
        # Vietnamese and English function words carry no topic: not on the request side
        self.assertEqual(skills._wanted("toi muon co gi de dung lam the nao voi cac"), [])
        self.assertEqual(skills._wanted("and or the for of with this"), [])
        rows = skills.rank("toi muon co gi de lam the nao de co color and palette", entries)
        self.assertEqual([(row["name"], row["why"]) for row in rows],
                         [("z-beta", "description:color description:palette")])
        # the catalog side keeps them: a request may still quote a description word for word
        self.assertIn("co", skills.tokens("co gi do lam"))


class PickTests(RootCase):
    def candidates(self, out):
        found = []
        for line in lines_starting(out, "CANDIDATE "):
            match = CANDIDATE.match(line)
            self.assertIsNotNone(match, line)
            found.append(match.groups())
        return found

    def test_pick_prints_scored_candidates_best_first(self):
        rc, out = self.cli(["pick", "--root", self.root, "--max", "2"],
                           "draw the color palette and the ledger")
        lines = out.splitlines()
        self.assertEqual(rc, 0)
        self.assertEqual(lines[0], "CATALOG 5 skills under %s" % self.root)
        got = self.candidates(out)
        self.assertEqual([(row[0], row[2], row[3]) for row in got],
                         [("z-beta", "lens", "model"), ("z-alpha", "lens", "model")])
        self.assertEqual([row[4] for row in got],
                         ["when_to_use:color description:palette", "description:ledger"])
        self.assertGreater(float(got[0][1]), float(got[1][1]))
        self.assertEqual(len(lines), 6)
        self.assertEqual(lines[3], "COMBO: z-beta,z-alpha")
        self.assertTrue(lines[-2].startswith("NEXT: "), lines[-2])
        self.assertEqual(lines[-1], "RESULT pick n=2")

    def test_combo_names_skills_on_distinct_request_parts_only(self):
        root = make_root(os.path.join(self.root, "combo"), {
            "z-ui-palette": skill_md("z-ui-palette", "color palette", "brand colors"),
            "z-ui-palette-two": skill_md("z-ui-palette-two", "color palette", "brand colors"),
            "z-game-design-flow": skill_md("z-game-design-flow", "onboarding flow audit",
                                           "game flow"),
            "z-psychology-bias": skill_md("z-psychology-bias", "cognitive bias", "bias scan"),
        })
        rc, out = self.cli(["pick", "--root", root, "--max", "4"],
                           "color palette and onboarding flow")
        self.assertEqual(rc, 0)
        combo_lines = lines_starting(out, "COMBO: ")
        self.assertEqual(len(combo_lines), 1, out)
        names = combo_lines[0].split(" ", 1)[1].split(",")
        self.assertEqual(names, ["z-game-design-flow", "z-ui-palette"])
        self.assertNotIn("z-ui-palette-two", names)
        self.assertNotIn("z-psychology-bias", names)

    def test_combo_skips_generic_words_and_user_only_skills(self):
        root = make_root(os.path.join(self.root, "combo2"), {
            "z-ui-palette": skill_md("z-ui-palette", "color palette", "brand colors"),
            "z-game-design-page": skill_md("z-game-design-page", "page report", "page docs"),
            "z-psychology-locked": skill_md("z-psychology-locked", "bias scan", "bias",
                                            "disable-model-invocation: true\n"),
        })
        rc, out = self.cli(["pick", "--root", root],
                           "use z-ui-palette, check bias and page")
        self.assertEqual(rc, 0)
        combo_lines = lines_starting(out, "COMBO: ")
        self.assertEqual(combo_lines, ["COMBO: z-ui-palette"], out)

    def test_pick_never_prints_more_than_max(self):
        rc, out = self.cli(["pick", "--root", self.root], "use")
        self.assertEqual(rc, 0)
        self.assertEqual([row[0] for row in self.candidates(out)],
                         ["z-alpha", "z-beta", "z-delta", "z-gamma", "z-locked"])
        self.assertIn("CANDIDATE z-locked score=2.00 kind=lens invoke=user why=when_to_use:use", out)
        self.assertEqual(out.splitlines()[-1], "RESULT pick n=5")
        rc, out = self.cli(["pick", "--root", self.root, "--max", "3"], "use")
        self.assertEqual([row[0] for row in self.candidates(out)], ["z-alpha", "z-beta", "z-delta"])
        self.assertEqual(out.splitlines()[-1], "RESULT pick n=3")

    def test_the_default_max_is_six(self):
        root = make_root(os.path.join(self.root, "many"),
                         {"z-s%d" % i: skill_md("z-s%d" % i, "shared word", "shared")
                          for i in range(1, 9)})
        rc, out = self.cli(["pick", "--root", root], "shared")
        self.assertEqual(rc, 0)
        self.assertEqual([row[0] for row in self.candidates(out)],
                         ["z-s%d" % i for i in range(1, 7)])
        self.assertEqual(out.splitlines()[-1], "RESULT pick n=6")

    def test_pick_on_empty_stdin_prints_none_and_exits_zero(self):
        rc, out = self.cli(["pick", "--root", self.root], "")
        lines = out.splitlines()
        self.assertEqual(rc, 0)
        self.assertEqual(lines[0], "CATALOG 5 skills under %s" % self.root)
        self.assertEqual((len(lines), lines[1], lines[-1]),
                         (5, "CANDIDATE none", "RESULT pick n=0"))
        self.assertEqual(lines[2], "COMBO: none")
        self.assertTrue(lines[3].startswith("NEXT: "), lines[3])

    def test_an_engine_skill_is_kind_engine(self):
        # every skill ties on "use", so the rows come in name order: z-alpha first
        with mock.patch.object(handoff, "SKILLS", ("z-beta",)):
            rc, out = self.cli(["pick", "--root", self.root], "use")
        got = self.candidates(out)
        self.assertEqual(rc, 0)
        self.assertEqual([row[0] for row in got],
                         ["z-alpha", "z-beta", "z-delta", "z-gamma", "z-locked"])
        self.assertEqual([row[2] for row in got], ["lens", "engine", "lens", "lens", "lens"])
        self.assertIn("CANDIDATE z-beta score=2.00 kind=engine invoke=model why=when_to_use:use", out)

    def test_pick_exits_2_on_a_bad_max_or_an_unknown_subcommand(self):
        for value in ("0", "x", "-1", "2.5"):
            with self.subTest(value=value):
                rc, out = self.cli(["pick", "--root", self.root, "--max", value], "use")
                self.assertEqual((rc, out), (2, ""))
        for args in (["frobnicate"], []):
            with self.subTest(args=args):
                self.assertEqual(self.cli(args, "use"), (2, ""))


class CallTests(RootCase):
    TO4 = ["z-alpha", "z-beta", "z-delta", "z-gamma"]

    def prompt(self, name):
        """The whole block a lens skill gets."""
        path = os.path.join(self.root, name, "SKILL.md")
        return [
            "SKILL %s" % name,
            "PATH %s" % path,
            "ROOT %s" % self.root,
            "KIND lens",
            "PROMPT:",
            "Skill: %s. Skill file: %s. Cite it as %s/<file>:<line> (SKILL.md or a "
            "reference file it names), relative to %s." % (name, path, name, self.root),
            "Task: [ONE LINE]. Root: [ROOT]. Today: [DATE].",
            "Slice: [SLICE]. Siblings cover (stay out): [SIBLINGS].",
            "Deadline: [the stall on the LANES line; at it, stop and return the partial "
            "brief plus what is missing].",
            "Question: [ONE precise question]",
        ]

    def test_two_lens_skills_print_two_briefs_in_one_wave(self):
        rc, out = self.cli(["call", "--to", "z-alpha,z-beta", "--root", self.root], FULL)
        self.assertEqual(rc, 0)
        for name in ("z-alpha", "z-beta"):
            path = os.path.join(self.root, name, "SKILL.md")
            self.assertTrue(os.path.isfile(path), path)
            self.assertEqual(block(out, name), self.prompt(name))
            self.assertIn("PATH %s" % path, block(out, name))
            self.assertIn("Skill file: %s." % path, "\n".join(block(out, name)))
        self.assertLess(out.index("SKILL z-alpha"), out.index("SKILL z-beta"))
        self.assertEqual(lines_starting(out, "WAVE "), ["WAVE 1: z-alpha z-beta"])
        self.assertTrue(out.splitlines()[-2].startswith("NEXT: "))
        self.assertEqual(out.splitlines()[-1],
                         "RESULT call action=lanes n=2 engine=0 skipped=0 failed=0")

    def test_waves_hold_cap_skills_and_the_default_cap_comes_from_the_mode(self):
        to = ",".join(self.TO4)
        rc, out = self.cli(["call", "--to", to, "--root", self.root, "--cap", "2"], FULL)
        self.assertEqual(rc, 0)
        self.assertEqual(lines_starting(out, "WAVE "),
                         ["WAVE 1: z-alpha z-beta", "WAVE 2: z-delta z-gamma"])
        self.assertEqual(out.splitlines()[-1],
                         "RESULT call action=lanes n=4 engine=0 skipped=0 failed=0")
        rc, out = self.cli(["call", "--to", to, "--root", self.root, "--cap", "4"], FULL)
        self.assertEqual(rc, 0)
        self.assertEqual(lines_starting(out, "WAVE "), ["WAVE 1: z-alpha z-beta z-delta z-gamma"])
        for mode in ("", "slow"):
            with self.subTest(mode=mode):
                cap = handoff.lane_policy(mode or "fast")[0]
                rc, out = self.cli(["call", "--to", to, "--root", self.root], FULL, mode=mode)
                self.assertEqual(rc, 0)
                self.assertEqual(lines_starting(out, "WAVE "), [
                    "WAVE 1: %s" % " ".join(self.TO4[:cap]),
                    "WAVE 2: %s" % " ".join(self.TO4[cap:])])

    def test_an_engine_skill_gets_a_handoff_and_no_prompt(self):
        alpha = os.path.join(self.root, "z-alpha", "SKILL.md")
        handoff_line = ("NEXT: HANDOFF: an engine skill owns a procedure and its state, so it "
                        "never runs in a lane. Run python3 %s call --self z-brainstorming "
                        "--to z-alpha --why \"plan it\" and follow its NEXT. It counts toward the "
                        "3-skill chain." % HANDOFF_PY)
        with mock.patch.object(handoff, "SKILLS", handoff.SKILLS + ("z-alpha",)):
            rc, out = self.cli(["call", "--to", "z-alpha,z-beta", "--root", self.root,
                                "--why", "plan it"], FULL)
            self.assertEqual(rc, 0, out)
            self.assertEqual(block(out, "z-alpha"),
                             ["SKILL z-alpha", "PATH %s" % alpha, "KIND engine", handoff_line])
            rc, bare = self.cli(["call", "--to", "z-alpha", "--root", self.root], FULL)
            rc, quoted = self.cli(["call", "--to", "z-alpha", "--root", self.root,
                                   "--why", 'say "hi"'], FULL)
        self.assertEqual(rc, 0)
        self.assertNotIn("PROMPT", "\n".join(block(out, "z-alpha")))
        self.assertEqual(block(out, "z-beta"), self.prompt("z-beta"))
        self.assertEqual(lines_starting(out, "WAVE "), ["WAVE 1: z-beta"])
        self.assertEqual(out.splitlines()[-1],
                         "RESULT call action=lanes n=1 engine=1 skipped=0 failed=0")
        # the default why, quoted so the printed command copies as one argument
        self.assertIn("--to z-alpha --why \"skills.py call\" and follow its NEXT.", bare)
        # a double quote inside why would end the quoted argument: it becomes a single quote
        self.assertIn("--to z-alpha --why \"say 'hi'\" and follow its NEXT.", quoted)
        self.assertNotIn('"hi"', quoted)

    def test_itself_is_skipped_an_unknown_name_fails_and_the_result_is_stay(self):
        self.assertEqual(skills.SELF, "z-brainstorming")
        to = "z-brainstorming,z-color-kit,z-use-for,z-nope,z-alph"
        rc, out = self.cli(["call", "--to", to, "--root", self.root], FULL)
        lines = out.splitlines()
        self.assertEqual(rc, 0)
        self.assertEqual(lines[:9], [
            "SKIP z-brainstorming: this skill owns the run",
            "FAIL z-color-kit: not a z-* skill under %s" % self.root,
            "NEAR: z-beta",
            "FAIL z-use-for: not a z-* skill under %s" % self.root,
            "NEAR: z-alpha z-beta z-delta",
            "FAIL z-nope: not a z-* skill under %s" % self.root,
            "NEAR: none",
            # a mistyped name shares no whole token: a shared prefix names the near ones
            "FAIL z-alph: not a z-* skill under %s" % self.root,
            "NEAR: z-alpha",
        ])
        self.assertEqual((len(lines), lines[-1]), (
            11, "RESULT call action=stay n=0 engine=0 skipped=1 failed=4"))
        self.assertNotIn("WAVE ", out)

    def test_a_user_only_skill_is_skipped_unless_the_request_names_it(self):
        rc, out = self.cli(["call", "--to", "z-locked", "--root", self.root], FULL)
        self.assertEqual(rc, 0)
        self.assertIn("SKIP z-locked: user-only (disable-model-invocation)", out)
        self.assertNotIn("SKILL z-locked", out)
        self.assertEqual(out.splitlines()[-1],
                         "RESULT call action=stay n=0 engine=0 skipped=1 failed=0")
        rc, out = self.cli(["call", "--to", "z-locked", "--root", self.root],
                           "use $z-locked for the audit")
        self.assertEqual(rc, 0)
        self.assertEqual(block(out, "z-locked"), self.prompt("z-locked"))
        self.assertNotIn("SKIP", out)
        self.assertEqual(lines_starting(out, "WAVE "), ["WAVE 1: z-locked"])
        self.assertEqual(out.splitlines()[-1],
                         "RESULT call action=lanes n=1 engine=0 skipped=0 failed=0")

    def test_to_is_split_on_commas_and_whitespace_and_deduplicated(self):
        to = "z-alpha, $z-beta `Z-Alpha`\tz-beta,"
        rc, out = self.cli(["call", "--to", to, "--root", self.root], FULL)
        self.assertEqual(rc, 0)
        self.assertEqual(lines_starting(out, "SKILL "), ["SKILL z-alpha", "SKILL z-beta"])
        self.assertEqual(out.splitlines()[-1],
                         "RESULT call action=lanes n=2 engine=0 skipped=0 failed=0")

    def test_short_slash_and_dollar_names_resolve_to_the_catalog_name(self):
        to = "alpha, /z-beta, $gamma, z-alpha"
        rc, out = self.cli(["call", "--to", to, "--root", self.root], FULL)
        self.assertEqual(rc, 0)
        self.assertEqual(lines_starting(out, "SKILL "),
                         ["SKILL z-alpha", "SKILL z-beta", "SKILL z-gamma"])
        self.assertEqual(out.splitlines()[-1],
                         "RESULT call action=lanes n=3 engine=0 skipped=0 failed=0")
        # the short name of this skill still hits the self-skip line
        rc, out = self.cli(["call", "--to", "brainstorming", "--root", self.root], FULL)
        self.assertEqual(rc, 0)
        self.assertEqual(lines_starting(out, "SKIP "),
                         ["SKIP z-brainstorming: this skill owns the run"])
        self.assertEqual(out.splitlines()[-1],
                         "RESULT call action=stay n=0 engine=0 skipped=1 failed=0")

    def test_call_on_empty_stdin_still_prints_the_briefs(self):
        rc, out = self.cli(["call", "--to", "z-alpha", "--root", self.root], "")
        lines = out.splitlines()
        self.assertEqual(rc, 0)
        self.assertEqual(block(out, "z-alpha"), self.prompt("z-alpha"))
        self.assertEqual(lines[-1], "RESULT call action=lanes n=1 engine=0 skipped=0 failed=0")
        # no request on stdin: the pace is unknown, and the NEXT line must not guess one
        self.assertIn("the pace is unknown", lines[-2])
        self.assertNotIn("PACE fast:", lines[-2])
        self.assertNotIn("LANES:", lines[-2])

    def test_the_next_line_follows_the_mode_and_the_pace(self):
        args = ["call", "--to", "z-alpha,z-beta", "--root", self.root]
        lead = "NEXT: one skill per call, all in ONE message. "
        engine = "Every ENGINE block is the hand-off its NEXT line names."
        lanes = (lead
                 + "SLOW or PACE full: one Agent call per LENS block, subagent_type z-skill-lane "
                 "(not installed: Explore, with agents/z-skill-lane.md read once and pasted "
                 "ahead of the prompt), prompt = PROMPT with the brackets filled, plus the "
                 "WATCH sleep, then run python3 %s cites --root %s on the FINDINGS lines before "
                 "any rule enters the draft. " % (CHECK_PY, self.root))
        fast = (lead + "PACE fast: name each PATH in the context of the dev-team/plan.md slice "
                "that needs it. " + engine)
        fitted = (lead + "PACE direct or short: Read every PATH in ONE message and apply them "
                  "one after the other. " + engine)
        stall = handoff.lane_policy("slow")[1]
        rc, out = self.cli(args, FULL, mode="slow")
        self.assertEqual(rc, 0)
        # call prints no LANES line: the Deadline bracket is filled from the prelude's
        self.assertEqual(lines_starting(out, "LANES:"), [])
        self.assertEqual(lines_starting(out, "NEXT: "), [
            lanes + handoff.watch_line(stall) + " " + engine
            + " Do not load a lens skill on the main thread under SLOW or PACE full."])
        for request, mode, expected in ((FULL, "", fast), (DIRECT, "", fitted), (SHORT, "", fitted),
                                        (DIRECT, "slow", fitted)):
            with self.subTest(request=request, mode=mode):
                rc, out = self.cli(args, request, mode=mode)
                self.assertEqual(rc, 0)
                self.assertEqual(lines_starting(out, "NEXT: "), [expected])

    def test_call_without_to_or_with_a_bad_cap_exits_2(self):
        bad = [["call"], ["call", "--to", ""], ["call", "--to", " , "]]
        bad += [["call", "--to", "z-alpha", "--root", self.root, "--cap", value]
                for value in ("0", "x", "-1", "2.5")]
        for args in bad:
            with self.subTest(args=args):
                self.assertEqual(self.cli(args, FULL), (2, ""))


class RepoCatalogTests(unittest.TestCase):
    """The real z-skills folder: every top-level skill is one z-* catalog entry."""

    def setUp(self):
        self.repo = os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.abspath(skills.__file__))))
        self.entries = skills.catalog(self.repo)

    def test_every_top_level_z_skill_is_cataloged(self):
        expected = sorted(
            name for name in os.listdir(self.repo)
            if name.startswith("z-") and name != skills.SELF
            and os.path.isfile(os.path.join(self.repo, name, "SKILL.md")))
        self.assertEqual([entry["name"] for entry in self.entries], expected)
        families = {skills.family(entry["name"]) for entry in self.entries}
        for family in ("ui", "game-design", "game-dev", "psychology"):
            self.assertIn(family, families)

    def test_a_multi_domain_request_combines_skills_across_families(self):
        detailed = skills._rank_all("game leaderboard audit and neo brutalism style",
                                    self.entries)
        chosen = skills.combo(detailed)
        self.assertEqual(chosen[0], "z-game-design-leaderboard-audit")
        self.assertIn("z-ui-neobrutalism", chosen)
        self.assertLessEqual(len(chosen), skills.COMBO_MAX)


if __name__ == "__main__":
    unittest.main()
