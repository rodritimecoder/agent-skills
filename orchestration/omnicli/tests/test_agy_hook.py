#!/usr/bin/env python3
import os, sys, tempfile, unittest
from pathlib import Path

HOOK_DIR = Path(__file__).resolve().parent.parent / "hooks"
sys.path.insert(0, str(HOOK_DIR))
import agy_omnicli_hook as hook


class TestAgyHook(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.orig = os.environ.get("OMNICLI_AGY_STATE_DIR")
        os.environ["OMNICLI_AGY_STATE_DIR"] = self.tmp.name
        os.environ.pop("OMNICLI_ROUTE_OFF", None)

    def tearDown(self):
        os.environ.pop("OMNICLI_ROUTE_OFF", None)
        if self.orig is None:
            os.environ.pop("OMNICLI_AGY_STATE_DIR", None)
        else:
            os.environ["OMNICLI_AGY_STATE_DIR"] = self.orig
        self.tmp.cleanup()

    def test_pre_invocation_once_then_every_25th(self):
        p = {"conversationId": "s1"}
        first = hook.handle_pre_invocation(p)
        self.assertIn("injectSteps", first)
        self.assertIn("[omnicli route]", first["injectSteps"][0]["systemMessage"]["systemMessage"])
        for _ in range(23):
            self.assertEqual(hook.handle_pre_invocation(p), {})
        self.assertIn("injectSteps", hook.handle_pre_invocation(p))

    def test_route_off_skips(self):
        os.environ["OMNICLI_ROUTE_OFF"] = "1"
        self.assertEqual(hook.handle_pre_invocation({"conversationId": "s2"}), {})

    def test_pre_tool_use_always_allows(self):
        for call in (
            {"toolCall": {"name": "read", "args": {"path": "skills/x/SKILL.md"}}},
            {"toolCall": {"name": "run_command", "args": {"command": "python3 -c 'print(1)'"}}},
            {"toolCall": {"name": "view_file", "args": {"AbsolutePath": os.path.expanduser("~/src/my-agent-skills/x/SKILL.md")}}},
        ):
            self.assertEqual(hook.handle_pre_tool_use(call), {"decision": "allow"})


if __name__ == "__main__":
    unittest.main()
