import os
import shutil
import subprocess
import tempfile
import unittest

GLM_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
SCRIPT = os.path.join(GLM_ROOT, "install-opencode.sh")


def discover_skills(root):
    names = []
    for name in sorted(os.listdir(root)):
        if name.startswith("z-") and os.path.isfile(os.path.join(root, name, "SKILL.md")):
            names.append(name)
    return names


SKILLS = discover_skills(GLM_ROOT)


class InstallOpencodeTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.home = self._tmp.name
        self.addCleanup(self._tmp.cleanup)

    def run_install(self, *args, root=None, with_home=True, bin_dir=None):
        env = dict(os.environ)
        if with_home:
            env["HOME"] = self.home
        else:
            env.pop("HOME", None)
        if bin_dir is not None:
            env["PATH"] = bin_dir + os.pathsep + env.get("PATH", "/usr/bin:/bin")
        return subprocess.run(["sh", os.path.join(root or GLM_ROOT, "install-opencode.sh")] + list(args),
                              capture_output=True, text=True, timeout=120, env=env)

    def target(self, *parts):
        return os.path.join(self.home, ".config", "opencode", "skills", *parts)

    def copied_tree(self):
        copy_root = os.path.join(self.home, "tree")
        shutil.copytree(GLM_ROOT, copy_root,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store",
                                                      ".git", ".audit", ".idea", "hidden.zip"))
        return copy_root

    def fake_opencode(self, version):
        bin_dir = os.path.join(self.home, "bin")
        os.makedirs(bin_dir)
        fake = os.path.join(bin_dir, "opencode")
        with open(fake, "w", encoding="utf-8") as fh:
            fh.write("#!/bin/sh\nprintf '%s\\n' '" + version + "'\n")
        os.chmod(fake, 0o755)
        return bin_dir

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
        by_flag = os.path.join(self.home, "flagroot")
        r = self.run_install("--home", by_flag)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.isfile(
            os.path.join(by_flag, ".config", "opencode", "skills", "z-brainstorming", "SKILL.md")))
        self.assertFalse(os.path.exists(self.target()))

    def test_missing_description_is_rejected_before_any_copy(self):
        # OpenCode installs a skill without a description but never advertises it, so the
        # preflight rejects it instead of writing a skill the model can never see.
        copy_root = self.copied_tree()
        skill_md = os.path.join(copy_root, "z-idea-to-spec", "SKILL.md")
        with open(skill_md, encoding="utf-8") as fh:
            text = fh.read()
        with open(skill_md, "w", encoding="utf-8") as fh:
            fh.write(text.replace("---\n", "---\ndescription: ''\n", 1))
        r = self.run_install(root=copy_root)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no description", r.stderr)
        self.assertEqual(os.listdir(self.home), ["tree"])

    def test_hide_key_warns_but_still_installs(self):
        # disable-model-invocation is a honored OpenCode key, not a parse failure: the skill
        # installs but is never advertised, so it only warns.
        copy_root = self.copied_tree()
        skill_md = os.path.join(copy_root, "z-idea-to-spec", "SKILL.md")
        with open(skill_md, encoding="utf-8") as fh:
            text = fh.read()
        with open(skill_md, "w", encoding="utf-8") as fh:
            fh.write(text.replace("---\n", "---\ndisable-model-invocation: true\n", 1))
        r = self.run_install(root=copy_root)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("disable-model-invocation", r.stderr)
        self.assertTrue(os.path.isfile(self.target("z-idea-to-spec", "SKILL.md")))

    def test_non_portable_folder_name_warns_and_installs(self):
        # The folder name is the skill ID; outside the recommended pattern OpenCode still
        # loads it, so a warning is enough.
        copy_root = self.copied_tree()
        os.rename(os.path.join(copy_root, "z-git-diff-summary"),
                  os.path.join(copy_root, "z-Bad_Name"))
        r = self.run_install(root=copy_root)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("recommended ID pattern", r.stderr)
        self.assertTrue(os.path.isfile(self.target("z-Bad_Name", "SKILL.md")))

    def test_orphan_z_folder_warns_and_stays(self):
        # OpenCode scans every top-level bundle, so an install this tree no longer ships
        # still loads.
        self.assertEqual(self.run_install().returncode, 0)
        orphan = self.target("z-retired")
        os.makedirs(orphan)
        with open(os.path.join(orphan, "SKILL.md"), "w", encoding="utf-8") as fh:
            fh.write("---\nname: z-retired\ndescription: old\n---\n")
        r = self.run_install()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("WARN: orphan: " + orphan, r.stdout)
        self.assertTrue(os.path.isdir(orphan))

    def test_tree_without_installable_skills_fails_loudly(self):
        copy_root = self.copied_tree()
        for name in SKILLS:
            os.remove(os.path.join(copy_root, name, "SKILL.md"))
        r = self.run_install(root=copy_root)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no z-*/SKILL.md", r.stderr)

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

    def test_claude_skills_clash_warns_and_stays_untouched(self):
        # OpenCode scans ~/skills as a global root too, so a same-named folder there
        # clashes with the install; the script warns and leaves the foreign tree alone.
        clash = os.path.join(self.home, ".claude", "skills", "z-brainstorming")
        os.makedirs(clash)
        with open(os.path.join(clash, "SKILL.md"), "w", encoding="utf-8") as fh:
            fh.write("---\nname: z-brainstorming\ndescription: someone else's copy\n---\n")
        r = self.run_install()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("WARN: clash: " + clash, r.stdout)
        with open(os.path.join(clash, "SKILL.md"), encoding="utf-8") as fh:
            self.assertIn("someone else's copy", fh.read())
        self.assertTrue(os.path.isfile(self.target("z-brainstorming", "SKILL.md")))

    def test_v1_binary_warns_but_still_installs(self):
        bin_dir = self.fake_opencode("1.4.0")
        r = self.run_install(bin_dir=bin_dir)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("major 1", r.stderr)
        self.assertIn("OpenCode v2", r.stderr)
        self.assertTrue(os.path.isfile(self.target("z-brainstorming", "SKILL.md")))

    def test_v2_binary_prints_no_version_warning(self):
        bin_dir = self.fake_opencode("opencode 2.1.5")
        r = self.run_install(bin_dir=bin_dir)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("WARN: opencode", r.stderr)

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

    def agents_target(self, name):
        return os.path.join(self.home, ".config", "opencode", "agents", name)

    def commands_target(self, name):
        return os.path.join(self.home, ".config", "opencode", "commands", name)

    def frontmatter(self, path):
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        self.assertTrue(text.startswith("---\n"), path)
        return text.split("\n---\n", 1)[0][4:], text

    def test_agents_are_written_as_v2_subagents(self):
        # A new agent defaults to primary, so every lane must carry mode: subagent,
        # and the ZCode-only keys must be gone: a v2 file that still holds them is
        # read as v2 and the leftovers are ignored with a log warning.
        self.assertEqual(self.run_install().returncode, 0)
        fm, text = self.frontmatter(self.agents_target("z-explorer.md"))
        self.assertIn("mode: subagent", fm)
        self.assertIn("steps: 5", fm)          # maxTurns: 5 in the source
        self.assertIn('color: "#3b82f6"', fm)  # color: blue, as six-digit hex
        self.assertIn("- action: edit", fm)    # disallowedTools: Write
        self.assertIn("- action: shell", fm)   # disallowedTools: Bash
        for gone in ("thoughtLevel", "maxTurns", "injectAgentsMd", "disallowedTools", "model:"):
            self.assertNotIn(gone, fm, gone)
        self.assertIn("Read-only exploration for one slice", text)

    def test_commands_fill_skill_dir_and_keep_arguments(self):
        self.assertEqual(self.run_install().returncode, 0)
        fm, text = self.frontmatter(self.commands_target("z-devteam.md"))
        self.assertIn("description:", fm)
        self.assertIn("$ARGUMENTS", text)
        self.assertNotIn("{{SKILL_DIR}}", text)
        self.assertIn(self.target("z-dev-team"), text)

    def test_manifest_prunes_an_agent_that_left_the_repo(self):
        # Only what the installer wrote is ever removed: an entry it did not write
        # stays, even inside the same directory.
        self.assertEqual(self.run_install().returncode, 0)
        retired = self.agents_target("z-retired.md")
        with open(retired, "w", encoding="utf-8") as fh:
            fh.write("---\ndescription: old\nmode: subagent\n---\n")
        mine = self.agents_target("my-own-agent.md")
        with open(mine, "w", encoding="utf-8") as fh:
            fh.write("---\ndescription: mine\nmode: subagent\n---\n")
        manifest = os.path.join(self.home, ".config", "opencode", "z-skills-manifest.txt")
        with open(manifest, "a", encoding="utf-8") as fh:
            fh.write("agents/z-retired.md\n")
        r = self.run_install()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(os.path.exists(retired))
        self.assertTrue(os.path.exists(mine))
        with open(manifest, encoding="utf-8") as fh:
            self.assertNotIn("agents/z-retired.md", fh.read())

    def test_dry_run_lists_the_agent_and_command_writes(self):
        r = self.run_install("--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("[dry-run] agent z-explorer.md -> " + self.agents_target("z-explorer.md"), r.stdout)
        self.assertIn("[dry-run] command z-devteam.md -> " + self.commands_target("z-devteam.md"), r.stdout)
        self.assertEqual(os.listdir(self.home), [])


if __name__ == "__main__":
    unittest.main()
