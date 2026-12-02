"""The shared HTTP fan-out cap is 8 and is vendored per skill (no cross-imports).

z-dev-team's lane window (PROVIDER_CAP) is 3 on purpose: those are subagent
slots, not extra threads inside zai_client. FAST clamps to 2. Do not fold
PROVIDER_CAP back into MAX_PARALLEL.
"""
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.dirname(HERE))
import handoff  # noqa: E402
import zai_client  # noqa: E402

PY_CONSTANTS = (
    ("z-requirements-code-audit/scripts/audit.py", "MAX_PARALLEL"),
    ("z-writing-plans/scripts/plan_tool.py", "MAX_WORKERS"),
    ("z-systematic-debugging/scripts/debug_tool.py", "MAX_API"),
)


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


class ProviderCapConsistent(unittest.TestCase):
    def test_source_of_truth_is_8(self):
        self.assertEqual(zai_client.MAX_PARALLEL, 8)

    def test_python_constants_match(self):
        for rel, name in PY_CONSTANTS:
            m = re.search(r"^%s\s*=\s*(\d+)\b" % name, read(rel), re.M)
            self.assertIsNotNone(m, "%s: %s not found" % (rel, name))
            self.assertEqual(int(m.group(1)), zai_client.MAX_PARALLEL, "%s: %s" % (rel, name))

    def test_devteam_lane_window_is_the_slow_ceiling(self):
        rel = "z-dev-team/scripts/devteam.py"
        m = re.search(r"^PROVIDER_CAP\s*=\s*(\d+)\b", read(rel), re.M)
        self.assertIsNotNone(m, "PROVIDER_CAP not found")
        self.assertEqual(int(m.group(1)), 3)
        tiers = re.search(
            r'^TIERS = \{"lite": \(1, 2\), "pro": \(2, 2\), "max": \(2, 3\), "api": \(3, 3\)\}',
            read(rel), re.M)
        self.assertIsNotNone(tiers, "TIERS no longer match the 3-wide window")
        shared = read("_shared/handoff.py")
        self.assertRegex(shared, r"(?m)^FAST_AGENT_CAP = 2$")
        self.assertRegex(shared, r"(?m)^SLOW_AGENT_CAP = 3$")
        self.assertRegex(shared, r"(?m)^FAST_STALL_MIN = 20$")
        self.assertRegex(shared, r"(?m)^SLOW_STALL_MIN = 45$")
        self.assertRegex(shared, r"(?m)^WATCH_POLL_S = 120$")
        self.assertIn("sleep 120 && echo LANE-WATCH", handoff.watch_line(20))
        self.assertNotIn("sleep 1200", handoff.watch_line(20))

    def test_context_sh_c8_clamps_to_agent_ceiling(self):
        rel = "z-brainstorming/scripts/context.sh"
        m = re.search(r"^c8\(\)\s*\{.*$", read(rel), re.M)
        self.assertIsNotNone(m, "c8() not found in " + rel)
        self.assertRegex(m.group(0), r"-gt 3 \]; then echo 3\b")
        self.assertNotIn("-gt %d" % zai_client.MAX_PARALLEL, m.group(0))


if __name__ == "__main__":
    unittest.main()
