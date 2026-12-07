import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

GLM_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
SCRIPT = os.path.join(GLM_ROOT, "install-hermes.sh")


def discover_skills(root):
    names = []
    for name in sorted(os.listdir(root)):
        if name.startswith("z-") and os.path.isfile(os.path.join(root, name, "SKILL.md")):
            names.append(name)
    return names


SKILLS = discover_skills(GLM_ROOT)


class InstallHermesTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.home = self._tmp.name
        self.addCleanup(self._tmp.cleanup)

    def run_install(self, *args, root=None, with_home=True, hermes_home=None):
        env = dict(os.environ)
        if with_home:
            env["HOME"] = self.home
        else:
            env.pop("HOME", None)
        if hermes_home is None:
            # Keep the default $HOME/.hermes resolution deterministic on machines
            # whose developer shell exports HERMES_HOME for the real install.
            env.pop("HERMES_HOME", None)
        else:
            env["HERMES_HOME"] = hermes_home
        return subprocess.run(["sh", os.path.join(root or GLM_ROOT, "install-hermes.sh")] + list(args),
                              capture_output=True, text=True, timeout=120, env=env)

    def target(self, *parts):
        return os.path.join(self.home, ".hermes", "skills", *parts)

    def copied_tree(self):
        copy_root = os.path.join(self.home, "tree")
        shutil.copytree(GLM_ROOT, copy_root,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store",
                                                      ".git", ".audit", ".idea", "hidden.zip"))
        return copy_root

    def read_skill_md(self, copy_root, folder):
        with open(os.path.join(copy_root, folder, "SKILL.md"), encoding="utf-8") as fh:
            return fh.read()

    def write_skill_md(self, copy_root, folder, text):
        with open(os.path.join(copy_root, folder, "SKILL.md"), "w", encoding="utf-8") as fh:
            fh.write(text)

    def insert_after_frontmatter_open(self, copy_root, folder, line):
        text = self.read_skill_md(copy_root, folder)
        self.write_skill_md(copy_root, folder, text.replace("---\n", "---\n" + line, 1))

    def test_dry_run_writes_nothing(self):
        r = self.run_install("--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(os.listdir(self.home), [])
        self.assertIn("Nothing written.", r.stdout)
        self.assertIn("files in %d skill folders" % len(SKILLS), r.stdout)

    def test_installs_every_skill_as_is_and_prunes_junk(self):
        copy_root = self.copied_tree()
        junk = os.path.join(copy_root, "z-brainstorming", "__pycache__")
        os.makedirs(junk)
        with open(os.path.join(junk, "ask.pyc"), "wb") as fh:
            fh.write(b"\x00junk")
        with open(os.path.join(copy_root, "z-brainstorming", ".DS_Store"), "wb") as fh:
            fh.write(b"\x00junk")
        # `opencode` and `.idea` carry harness-local or editor files, never skill payload.
        oc_dir = os.path.join(copy_root, "z-find-skills", "opencode")
        os.makedirs(oc_dir)
        with open(os.path.join(oc_dir, "leftover.md"), "w", encoding="utf-8") as fh:
            fh.write("drop me\n")
        os.makedirs(os.path.join(copy_root, "z-find-skills", ".idea"))
        r = self.run_install(root=copy_root)
        self.assertEqual(r.returncode, 0, r.stderr)
        for name in SKILLS:
            self.assertTrue(os.path.isfile(self.target(name, "SKILL.md")), name)
        for dirpath, dirnames, filenames in os.walk(os.path.dirname(self.target())):
            self.assertNotIn("__pycache__", dirnames, dirpath)
            self.assertNotIn("opencode", dirnames, dirpath)
            self.assertNotIn(".idea", dirnames, dirpath)
            self.assertNotIn(".DS_Store", filenames, dirpath)
            self.assertFalse([f for f in filenames if f.endswith(".pyc")], dirpath)
        with open(self.target("z-brainstorming", "agents", "z-explorer.md"), encoding="utf-8") as fh:
            with open(os.path.join(GLM_ROOT, "z-brainstorming", "agents", "z-explorer.md"),
                      encoding="utf-8") as src:
                self.assertEqual(fh.read(), src.read())

    def test_home_flag_picks_the_root(self):
        # --home sets the Hermes home itself (the --home counterpart of $HERMES_HOME,
        # like dsh's --home is the counterpart of $DSH_HOME): skills land in home/skills.
        by_flag = os.path.join(self.home, "flagroot")
        r = self.run_install("--home", by_flag)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.isfile(os.path.join(by_flag, "skills", "z-brainstorming", "SKILL.md")))
        self.assertFalse(os.path.exists(self.target()))

    def test_hermes_home_env_override_wins(self):
        # HERMES_HOME is the harness's own override (hermes_constants.get_hermes_home):
        # when set, the skills dir is $HERMES_HOME/skills, not $HOME/.hermes/skills.
        by_env = os.path.join(self.home, "envroot")
        r = self.run_install(hermes_home=by_env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.isfile(os.path.join(by_env, "skills", "z-brainstorming", "SKILL.md")))
        self.assertFalse(os.path.exists(self.target()))

    def test_missing_frontmatter_name_warns_and_installs(self):
        # Hermes falls back to the parent folder name when name: is absent, so this
        # installs fine; the preflight only notes the fallback.
        copy_root = self.copied_tree()
        text = self.read_skill_md(copy_root, "z-idea-to-spec")
        self.write_skill_md(copy_root, "z-idea-to-spec", re.sub(r"(?m)^name:.*\n", "", text, count=1))
        r = self.run_install(root=copy_root)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("no name in frontmatter", r.stderr)
        self.assertIn("z-idea-to-spec", r.stderr)
        self.assertTrue(os.path.isfile(self.target("z-idea-to-spec", "SKILL.md")))

    def test_missing_description_without_body_fallback_is_rejected(self):
        # No frontmatter description and a body whose first non-heading line is absent:
        # Hermes lists the skill with an empty description, which reads as a broken
        # install, so the preflight rejects it before any copy.
        copy_root = self.copied_tree()
        self.write_skill_md(copy_root, "z-idea-to-spec",
                            "---\nname: z-idea-to-spec\ndescription: ''\n---\n# Heading only\n\n")
        r = self.run_install(root=copy_root)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no description", r.stderr)
        self.assertEqual(os.listdir(self.home), ["tree"])

    def test_description_falls_back_to_first_body_line(self):
        # Hermes takes the first non-heading body line when the frontmatter description
        # is absent: the skill works, so the install proceeds with a note.
        copy_root = self.copied_tree()
        self.write_skill_md(copy_root, "z-idea-to-spec",
                            "---\nname: z-idea-to-spec\n---\n# Title\nUse this when you need X.\n")
        r = self.run_install(root=copy_root)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("first body line", r.stderr)
        self.assertTrue(os.path.isfile(self.target("z-idea-to-spec", "SKILL.md")))

    def test_over_1024_char_description_warns_but_installs(self):
        # Hermes truncates the catalog description to 1024 chars and never drops the
        # skill, so this is a warning, unlike ZCode's hard 1024 gate.
        copy_root = self.copied_tree()
        self.insert_after_frontmatter_open(copy_root, "z-idea-to-spec",
                                           "description: '" + "x" * 1100 + "'\n")
        r = self.run_install(root=copy_root)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("1024", r.stderr)
        self.assertTrue(os.path.isfile(self.target("z-idea-to-spec", "SKILL.md")))

    def test_over_4000_char_frontmatter_block_warns(self):
        # Hermes parses only the first 4000 chars of SKILL.md for frontmatter; a block
        # that spans past the cut may not parse (name/description fall back), so warn.
        copy_root = self.copied_tree()
        self.insert_after_frontmatter_open(copy_root, "z-idea-to-spec",
                                           "description: '" + "x" * 4500 + "'\n")
        r = self.run_install(root=copy_root)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("4000", r.stderr)
        self.assertTrue(os.path.isfile(self.target("z-idea-to-spec", "SKILL.md")))

    def test_over_64_char_name_warns_but_installs(self):
        # Hermes truncates names at MAX_NAME_LENGTH = 64; the install itself is fine.
        copy_root = self.copied_tree()
        text = self.read_skill_md(copy_root, "z-idea-to-spec")
        self.write_skill_md(copy_root, "z-idea-to-spec",
                            re.sub(r"(?m)^name:.*\n", "name: " + "a" * 70 + "\n", text, count=1))
        r = self.run_install(root=copy_root)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("64", r.stderr)
        self.assertTrue(os.path.isfile(self.target("z-idea-to-spec", "SKILL.md")))

    def test_duplicate_names_are_rejected_before_any_copy(self):
        # Hermes keeps the first of two same-name skills (first-wins), so a duplicate
        # name would silently hide one of ours: hard error.
        copy_root = self.copied_tree()
        other = self.read_skill_md(copy_root, "z-idea-to-spec")
        theirs = re.search(r"(?m)^name:[ \t]*(.+)$", other).group(1).strip()
        text = self.read_skill_md(copy_root, "z-git-diff-summary")
        self.write_skill_md(copy_root, "z-git-diff-summary",
                            re.sub(r"(?m)^name:.*\n", "name: %s\n" % theirs, text, count=1))
        r = self.run_install(root=copy_root)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("duplicate", r.stderr)
        self.assertIn(theirs, r.stderr)
        self.assertEqual(os.listdir(self.home), ["tree"])

    def test_nested_skill_md_duplicate_is_rejected(self):
        # z-awesome-gamedev ships nested SKILL.md files and Hermes discovers them as
        # standalone skills, so a nested name colliding with a top-level one hides the
        # loser exactly like a top-level duplicate: hard error.
        copy_root = self.copied_tree()
        nested_dir = os.path.join(copy_root, "z-find-skills", "skills", "disciplines", "z-twin")
        os.makedirs(nested_dir)
        with open(os.path.join(nested_dir, "SKILL.md"), "w", encoding="utf-8") as fh:
            fh.write("---\nname: z-brainstorming\ndescription: nested twin\n---\nbody\n")
        r = self.run_install(root=copy_root)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("nested", r.stderr)
        self.assertIn("z-brainstorming", r.stderr)
        self.assertEqual(os.listdir(self.home), ["tree"])

    def test_platform_list_excluding_this_os_warns(self):
        # skill_matches_platform: a platforms: list that does not match sys.platform
        # makes Hermes skip the skill on this OS (absent = all platforms).
        other = {"darwin": "[windows]", "win32": "[linux]"}.get(sys.platform, "[windows]")
        copy_root = self.copied_tree()
        self.insert_after_frontmatter_open(copy_root, "z-idea-to-spec",
                                           "platforms: %s\n" % other)
        r = self.run_install(root=copy_root)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("platforms", r.stderr)
        self.assertTrue(os.path.isfile(self.target("z-idea-to-spec", "SKILL.md")))

    def test_tree_without_installable_skills_fails_loudly(self):
        copy_root = self.copied_tree()
        for name in SKILLS:
            os.remove(os.path.join(copy_root, name, "SKILL.md"))
        r = self.run_install(root=copy_root)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no z-*/SKILL.md", r.stderr)

    def test_orphan_z_folder_warns_and_stays(self):
        # Hermes scans every folder holding a SKILL.md, so an install this tree no
        # longer ships still loads next to the current ones.
        self.assertEqual(self.run_install().returncode, 0)
        orphan = self.target("z-retired")
        os.makedirs(orphan)
        with open(os.path.join(orphan, "SKILL.md"), "w", encoding="utf-8") as fh:
            fh.write("---\nname: z-retired\ndescription: old\n---\n")
        r = self.run_install()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("WARN: orphan: " + orphan, r.stdout)
        self.assertTrue(os.path.isdir(orphan))

    def test_foreign_and_stale_folders_are_warned_not_touched(self):
        foreign = self.target("my-own-skill", "nested")
        os.makedirs(foreign)
        with open(os.path.join(foreign, "keep.md"), "w", encoding="utf-8") as fh:
            fh.write("keep\n")
        stale = self.target("brainstorming")
        os.makedirs(stale)
        r = self.run_install()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.isdir(foreign))
        with open(os.path.join(foreign, "keep.md"), encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "keep\n")
        self.assertIn("WARN: stale: " + stale, r.stdout)
        self.assertTrue(os.path.isdir(stale))
        self.assertTrue(os.path.isfile(self.target("z-brainstorming", "SKILL.md")))

    def test_name_clash_with_existing_target_skill_warns(self):
        # First-wins dedup is by frontmatter name across everything Hermes scans, so a
        # same-name skill already under the skills root (here a category bundle) hides
        # one of the two copies; warn and leave the foreign skill alone.
        clash_dir = self.target("creative", "their-skill")
        os.makedirs(clash_dir)
        with open(os.path.join(clash_dir, "SKILL.md"), "w", encoding="utf-8") as fh:
            fh.write("---\nname: z-brainstorming\ndescription: someone else's copy\n---\n")
        r = self.run_install()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("WARN: clash: " + os.path.join(clash_dir, "SKILL.md"), r.stdout)
        with open(os.path.join(clash_dir, "SKILL.md"), encoding="utf-8") as fh:
            self.assertIn("someone else's copy", fh.read())
        self.assertTrue(os.path.isfile(self.target("z-brainstorming", "SKILL.md")))

    def test_rerun_is_idempotent_and_replaces_changed_files(self):
        self.assertEqual(self.run_install().returncode, 0)
        installed = self.target("z-brainstorming", "SKILL.md")
        with open(installed, "a", encoding="utf-8") as fh:
            fh.write("my edit\n")
        self.assertEqual(self.run_install().returncode, 0)
        with open(installed, encoding="utf-8") as fh:
            self.assertNotIn("my edit", fh.read())
        for dirpath, dirnames, filenames in os.walk(os.path.dirname(self.target())):
            self.assertEqual([f for f in filenames if f.endswith(".bak")], [], dirpath)

    def test_inventory_prints_dest_and_counts(self):
        r = self.run_install()
        self.assertEqual(r.returncode, 0, r.stderr)
        out = r.stdout
        self.assertIn("dest: " + self.target() + "/", out)
        self.assertIn("    SKILL.md\n", out)
        self.assertIn("  " + self.target("z-brainstorming") + "/", out)
        self.assertIn("files in %d skill folders" % len(SKILLS), out)

    def test_missing_home_is_rejected(self):
        r = self.run_install(with_home=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("HOME", r.stderr)
        self.assertEqual(os.listdir(self.home), [])


if __name__ == "__main__":
    unittest.main()
