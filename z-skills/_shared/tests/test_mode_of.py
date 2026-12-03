"""mode_of: FAST is the default, SLOW only on an explicit directive."""
import io
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

import handoff  # noqa: E402

SESSION_VARS = ("ZCODE_SESSION_ID", "CLAUDE_CODE_SESSION_ID", "CLAUDE_SESSION_ID")


def no_session_env():
    """The test env, without any session id: the harness-without-ids case."""
    stripped = dict(os.environ)
    for name in SESSION_VARS:
        stripped.pop(name, None)
    return stripped


class DirectiveTests(unittest.TestCase):
    def test_bare_slow_directives(self):
        for text in ("SLOW", "SLOW mode", "slow mode", "che do slow",
                     "che do chat luong",
                     "Ch\u1ebf \u0111\u1ed9 ch\u1ea5t l\u01b0\u1ee3ng",
                     "uu tien chat luong",
                     "\u01b0u ti\u00ean ch\u1ea5t l\u01b0\u1ee3ng",
                     "quality mode", "SLOW di anh", "SLOW please",
                     "SLOW mode\nl\u00e0m ti\u1ebfp"):
            with self.subTest(text=text):
                self.assertEqual(handoff.mode_of(text, ""), "slow")

    def test_bare_fast_directives(self):
        for text in ("FAST", "FAST mode", "fast mode",
                     "FAST mode. B\u01b0\u1edbc 1.",
                     "FAST mode\nl\u00e0m ti\u1ebfp"):
            with self.subTest(text=text):
                self.assertEqual(handoff.mode_of(text, ""), "fast")

    def test_imperative_directives(self):
        self.assertEqual(
            handoff.mode_of("D\u00f9ng SLOW mode cho ph\u1ea7n refactor.", ""),
            "slow")
        self.assertEqual(
            handoff.mode_of("Chuy\u1ec3n sang SLOW mode \u0111i", ""), "slow")
        self.assertEqual(
            handoff.mode_of("Anh ch\u1ea1y SLOW mode gi\u00fap", ""), "slow")
        self.assertEqual(handoff.mode_of("use FAST mode", ""), "fast")
        self.assertEqual(
            handoff.mode_of("D\u00f9ng ch\u1ebf \u0111\u1ed9 fast", ""), "fast")
        self.assertEqual(handoff.mode_of("chay SLOW mode giup anh", ""), "slow")
        self.assertEqual(handoff.mode_of("hay chay slow", ""), "slow")

    def test_lam_and_using_ask_only_the_default_mode(self):
        # The old classifier took "lam fast" as FAST; SLOW keeps needing a real
        # imperative, because "Lam SLOW mode ..." is as often a complaint.
        self.assertEqual(handoff.mode_of("l\u00e0m fast \u0111i", "slow"), "fast")
        self.assertEqual(handoff.mode_of("Using FAST mode", ""), "fast")
        self.assertEqual(handoff.mode_of("l\u00e0m SLOW mode \u0111i", ""), "fast")
        self.assertEqual(
            handoff.mode_of("L\u00e0m sao SLOW mode b\u1ecb b\u1eadt?", ""), "fast")

    def test_correction_directives(self):
        self.assertEqual(
            handoff.mode_of("SLOW please, but actually FAST", ""), "fast")
        self.assertEqual(
            handoff.mode_of("FAST mode, th\u1ef1c ra slow mode", ""), "slow")
        self.assertEqual(
            handoff.mode_of("dung fast, or rather slow mode", ""), "slow")

    def test_flags_count_anywhere(self):
        self.assertEqual(handoff.mode_of("run it --slow", ""), "slow")
        self.assertEqual(handoff.mode_of("deploy /fast now", ""), "fast")
        self.assertEqual(handoff.mode_of("--fast", ""), "fast")
        self.assertEqual(handoff.mode_of("/slow", ""), "slow")

    def test_the_later_directive_wins(self):
        self.assertEqual(
            handoff.mode_of("che do chat luong. Chuy\u1ec3n sang FAST.", ""),
            "fast")
        self.assertEqual(
            handoff.mode_of("FAST mode nh\u01b0ng m\u00e0 slow mode", ""), "slow")


class MentionTests(unittest.TestCase):
    def test_real_mentions_are_not_directives(self):
        cases = (
            "S\u1eeda lu\u00f4n v\u1ea5n \u0111\u1ec1 l\u00e2u l\u00e2u t\u1ef1 \u00fd "
            "chuy\u1ec3n sang SLOW mode.",
            "Ch\u1ec9nh s\u1eeda SLOW mode trong skills",
            "T\u1ea1i sao session l\u00fac n\u00e0o c\u0169ng v\u00e0o SLOW mode?",
            '"SLOW mode" l\u00e0 g\u00ec?',
            "s\u1eeda l\u1ed7i Deploy. Ngo\u00e0i ra SLOW mode \u0111ang ch\u1eadm.",
            "FAST mode. B\u01b0\u1edbc 1. Sau \u0111\u00f3 ki\u1ec3m tra SLOW mode "
            "c\u00f3 \u0111\u00fang kh\u00f4ng",
            "khi co yeu cau moi co quyen chay SLOW mode",
            "chi khi co yeu cau moi chay SLOW mode",
            "moi co quyen chay SLOW mode khi can",
            "only on explicit request run SLOW mode",
            "make the search fast",
            "build an interactive dashboard",
        )
        for text in cases:
            with self.subTest(text=text):
                self.assertEqual(handoff.mode_of(text, ""), "fast")

    def test_quoted_and_fenced_spans_are_removed_before_matching(self):
        self.assertEqual(
            handoff.mode_of('S\u1eeda lu\u00f4n "SLOW mode" trong skills', ""),
            "fast")
        self.assertEqual(handoff.mode_of("x `SLOW mode` y", ""), "fast")
        self.assertEqual(
            handoff.mode_of("ghi vao day:\n```\nSLOW mode\n```\nxong", ""),
            "fast")

    def test_a_complaint_starting_with_the_phrase_is_not_a_directive(self):
        self.assertEqual(handoff.mode_of("SLOW mode \u0111ang ch\u1eadm.", ""),
                         "fast")
        self.assertEqual(
            handoff.mode_of("FAST mode build it, but switch to SLOW", ""),
            "fast")

    def test_refusals_block_that_mode(self):
        self.assertEqual(handoff.mode_of("khong dung fast", ""), "fast")
        self.assertEqual(handoff.mode_of("khong dung slow", ""), "fast")
        self.assertEqual(handoff.mode_of("do not use FAST mode", ""), "fast")
        self.assertEqual(handoff.mode_of("without slow mode please", ""), "fast")

    def test_a_refusal_does_not_select_the_other_mode(self):
        self.assertEqual(handoff.mode_of("khong dung slow, FAST thoi", ""),
                         "fast")

    def test_empty_text_is_fast(self):
        self.assertEqual(handoff.mode_of("", "slow"), "fast")
        self.assertEqual(handoff.mode_of("   \n", ""), "fast")


class StampTests(unittest.TestCase):
    def test_no_directive_keeps_the_stamp(self):
        self.assertEqual(handoff.mode_of("build a login page", "slow"), "slow")
        self.assertEqual(handoff.mode_of("build a login page", "fast"), "fast")

    def test_a_stored_normal_is_fast(self):
        self.assertEqual(handoff.mode_of("build a login page", "normal"), "fast")
        self.assertEqual(handoff.mode_of("build a login page", ""), "fast")

    def test_a_followup_without_a_mode_word_keeps_slow(self):
        self.assertEqual(handoff.mode_of("also fix the settings page", "slow"),
                         "slow")

    def test_a_mention_keeps_the_stamp_too(self):
        self.assertEqual(
            handoff.mode_of(
                "T\u1ea1i sao session l\u00fac n\u00e0o c\u0169ng v\u00e0o SLOW mode?",
                "slow"),
            "slow")


class StampedModeTests(unittest.TestCase):
    NOW = 1800000000.0

    def test_fast_always_stays_fast(self):
        self.assertEqual(handoff.stamped_mode("fast", None, ""), "fast")
        self.assertEqual(
            handoff.stamped_mode("fast", self.NOW - 999999, "other", now=self.NOW),
            "fast")

    def test_anything_but_fast_or_slow_is_empty(self):
        self.assertEqual(handoff.stamped_mode("normal", self.NOW, ""), "")
        self.assertEqual(handoff.stamped_mode("", self.NOW, ""), "")

    def test_a_fresh_slow_stamp_from_this_session_holds(self):
        with mock.patch.dict(os.environ, {"ZCODE_SESSION_ID": "s1"}):
            self.assertEqual(
                handoff.stamped_mode("slow", self.NOW - 60, "s1", now=self.NOW),
                "slow")
            self.assertEqual(
                handoff.stamped_mode("slow", self.NOW - handoff.SLOW_STAMP_TTL_S,
                                     "s1", now=self.NOW),
                "slow")

    def test_an_expired_slow_stamp_is_dropped(self):
        with mock.patch.dict(os.environ, {"ZCODE_SESSION_ID": "s1"}):
            self.assertEqual(
                handoff.stamped_mode(
                    "slow", self.NOW - handoff.SLOW_STAMP_TTL_S - 1, "s1",
                    now=self.NOW),
                "")

    def test_a_slow_stamp_from_another_session_is_dropped(self):
        with mock.patch.dict(os.environ, {"ZCODE_SESSION_ID": "s1"}):
            self.assertEqual(
                handoff.stamped_mode("slow", self.NOW - 60, "s2", now=self.NOW),
                "")

    def test_an_old_format_stamp_without_a_session_is_dropped(self):
        with mock.patch.dict(os.environ, {"ZCODE_SESSION_ID": "s1"}):
            self.assertEqual(
                handoff.stamped_mode("slow", self.NOW - 60, "", now=self.NOW),
                "")

    def test_no_session_on_either_side_keeps_slow(self):
        with mock.patch.dict(os.environ, no_session_env(), clear=True):
            self.assertEqual(
                handoff.stamped_mode("slow", self.NOW - 60, "", now=self.NOW),
                "slow")

    def test_a_missing_or_bad_timestamp_is_dropped(self):
        self.assertEqual(handoff.stamped_mode("slow", None, "s1"), "")
        self.assertEqual(handoff.stamped_mode("slow", "late", "s1"), "")


class ChainIsFreshTests(unittest.TestCase):
    NOW = 1800000000.0

    def body(self, **extra):
        body = {"continue": True, "mode": "fast", "ts": self.NOW - 60}
        body.update(extra)
        return body

    def test_a_fresh_same_session_chain_is_fast(self):
        with mock.patch.dict(os.environ, {"ZCODE_SESSION_ID": "s1"}):
            self.assertTrue(handoff.chain_is_fresh(self.body(session="s1"),
                                                   now=self.NOW))

    def test_a_chain_without_a_timestamp_is_never_fresh(self):
        with mock.patch.dict(os.environ, {"ZCODE_SESSION_ID": "s1"}):
            self.assertFalse(handoff.chain_is_fresh(
                {"continue": True, "mode": "fast"}, now=self.NOW))

    def test_a_foreign_session_chain_is_not_fresh(self):
        with mock.patch.dict(os.environ, {"ZCODE_SESSION_ID": "s1"}):
            self.assertFalse(handoff.chain_is_fresh(self.body(session="s2"),
                                                    now=self.NOW))
            self.assertFalse(handoff.chain_is_fresh(self.body(), now=self.NOW))

    def test_no_session_on_either_side_expires_after_six_hours(self):
        with mock.patch.dict(os.environ, no_session_env(), clear=True):
            self.assertTrue(handoff.chain_is_fresh(self.body(), now=self.NOW))
            self.assertFalse(handoff.chain_is_fresh(
                self.body(ts=self.NOW - handoff.CHAIN_TTL_NO_SESSION_S - 1),
                now=self.NOW))

    def test_a_same_session_chain_expires_after_a_day(self):
        with mock.patch.dict(os.environ, {"ZCODE_SESSION_ID": "s1"}):
            self.assertTrue(handoff.chain_is_fresh(
                self.body(session="s1", ts=self.NOW - 3600), now=self.NOW))
            self.assertFalse(handoff.chain_is_fresh(
                self.body(session="s1", ts=self.NOW - handoff.CHAIN_TTL_S - 1),
                now=self.NOW))

    def test_a_slow_or_closed_chain_is_not_fast(self):
        self.assertFalse(handoff.chain_is_fresh(self.body(mode="slow"),
                                                now=self.NOW))
        self.assertFalse(handoff.chain_is_fresh(
            self.body(**{"continue": False}), now=self.NOW))
        self.assertFalse(handoff.chain_is_fresh("nope", now=self.NOW))


class DropNoteTests(unittest.TestCase):
    NOW = 1800000000.0

    def setUp(self):
        # the handoff module is shared by every test file in one run: a test that read a
        # dropped stamp elsewhere leaves its note in this global
        handoff.LAST_IGNORED_STAMP = ""

    def test_no_note_when_the_stamp_holds(self):
        with mock.patch.dict(os.environ, {"ZCODE_SESSION_ID": "s1"}):
            self.assertEqual(
                handoff.stamp_drop_note("slow", self.NOW - 60, "s1", now=self.NOW),
                "")

    def test_note_names_a_foreign_session(self):
        with mock.patch.dict(os.environ, {"ZCODE_SESSION_ID": "s1"}):
            note = handoff.stamp_drop_note("slow", self.NOW - 60, "s2",
                                           now=self.NOW)
        self.assertIn("from another session", note)
        self.assertIn("say SLOW mode to resume SLOW", note)

    def test_note_names_the_age(self):
        with mock.patch.dict(os.environ, {"ZCODE_SESSION_ID": "s1"}):
            note = handoff.stamp_drop_note(
                "slow", self.NOW - 2 * 86400, "s1", now=self.NOW)
        self.assertIn("2 days old", note)

    def test_note_names_the_old_format(self):
        with mock.patch.dict(os.environ, {"ZCODE_SESSION_ID": "s1"}):
            note = handoff.stamp_drop_note("slow", self.NOW - 60, "",
                                           now=self.NOW)
        self.assertIn("old format", note)

    def test_read_mode_stamp_sets_the_note_and_the_prelude_prints_it(self):
        root = tempfile.mkdtemp(prefix="note-")
        self.addCleanup(shutil.rmtree, root, True)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(root)
        path = os.path.join(root, ".claude", "dev-team", "mode")
        os.makedirs(os.path.dirname(path))
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("slow %d\n" % (int(time.time()) - 2 * 86400))
        with mock.patch.dict(os.environ, no_session_env(), clear=True):
            self.assertEqual(handoff.read_mode_stamp(), "")
            self.assertIn("a SLOW stamp", handoff.LAST_IGNORED_STAMP)
            buf = io.StringIO()
            with mock.patch.object(sys, "stdout", buf):
                handoff._note_dropped_stamp("fast")
            self.assertIn("NOTE: a SLOW stamp", buf.getvalue())
            self.assertEqual(handoff.LAST_IGNORED_STAMP, "")

    def test_a_fresh_slow_stamp_is_read_back(self):
        root = tempfile.mkdtemp(prefix="note-ok-")
        self.addCleanup(shutil.rmtree, root, True)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(root)
        path = os.path.join(root, ".claude", "dev-team", "mode")
        os.makedirs(os.path.dirname(path))
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("slow %d s9\n" % int(time.time()))
        with mock.patch.dict(os.environ, {"ZCODE_SESSION_ID": "s9"}):
            self.assertEqual(handoff.read_mode_stamp(), "slow")
            self.assertEqual(handoff.LAST_IGNORED_STAMP, "")

    def test_the_written_stamp_round_trips(self):
        root = tempfile.mkdtemp(prefix="stamp-io-")
        self.addCleanup(shutil.rmtree, root, True)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(root)
        with mock.patch.dict(os.environ, {"ZCODE_SESSION_ID": "s1"}):
            handoff.write_mode_stamp("slow")
            with open(os.path.join(root, ".claude", "dev-team", "mode"),
                      encoding="utf-8") as fh:
                parts = fh.readline().split()
            self.assertEqual(parts[0], "slow")
            self.assertEqual(parts[2], "s1")
            self.assertEqual(handoff.read_mode_stamp(), "slow")


class WriteChainBodyTests(unittest.TestCase):
    """The ask.py writers carry the same session-scoped stamp fields."""

    def test_write_mode_and_write_chain_add_ts_and_session(self):
        scripts = os.path.join(HERE, "..", "..", "z-brainstorming", "scripts")
        sys.path.insert(0, scripts)
        try:
            import ask  # noqa: F401
            dest = os.path.join(tempfile.mkdtemp(prefix="wmode-"), "mode.json")
            with mock.patch.dict(os.environ, {"ZCODE_SESSION_ID": "s1"}):
                ask._write_mode(dest, "slow")
                body = json.load(open(dest))
                self.assertEqual(body["mode"], "slow")
                self.assertEqual(body["session"], "s1")
                self.assertIsInstance(body["ts"], int)
                chain = os.path.join(os.path.dirname(dest), "chain.json")
                ask.write_chain(chain, "A", "fast", mode="fast", nxt=[])
                chain_body = json.load(open(chain))
                self.assertEqual(chain_body["mode"], "fast")
                self.assertEqual(chain_body["session"], "s1")
                self.assertIsInstance(chain_body["ts"], int)
        finally:
            sys.path.remove(scripts)


if __name__ == "__main__":
    unittest.main()
