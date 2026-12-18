"""MCP-level tests: start the real server over stdio and talk to it with the mcp client."""

from __future__ import annotations

import os
import subprocess
import sys
import unittest

from _fake_tc import FakeTC
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

TOKEN = "dummy-token-for-tests"

EXPECTED_TOOLS = {
    "tc_list_activity",
    "tc_list_children",
    "tc_get_child",
    "tc_list_classrooms",
    "tc_list_conference_reports",
    "tc_list_events",
    "tc_list_forms",
    "tc_get_form",
    "tc_list_form_templates",
    "tc_get_lesson_set",
    "tc_list_levels",
    "tc_list_levels_by_date",
    "tc_list_online_applications",
    "tc_get_online_application",
    "tc_list_schools",
    "tc_list_sessions",
    "tc_list_users",
    "tc_get_user",
    "tc_get",
}


class StdioServerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.fake = FakeTC().start()
        self.addCleanup(self.fake.stop)

    async def test_tools_list_is_read_only_and_complete(self) -> None:
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "transparent_classroom_mcp"],
            env={"TC_API_TOKEN": TOKEN, "TC_BASE_URL": self.fake.url},
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = (await session.list_tools()).tools
                self.assertEqual({t.name for t in tools}, EXPECTED_TOOLS)
                for tool in tools:
                    with self.subTest(tool=tool.name):
                        self.assertIsNotNone(tool.annotations)
                        self.assertIs(tool.annotations.readOnlyHint, True)
                        self.assertIs(tool.annotations.destructiveHint, False)

                result = await session.call_tool("tc_list_schools", {})
                self.assertFalse(result.isError)

        self.assertEqual(len(self.fake.requests), 1)
        recorded = self.fake.requests[0]
        self.assertEqual((recorded.method, recorded.path), ("GET", "/api/v1/schools.json"))
        self.assertEqual(recorded.headers.get("x-transparentclassroomtoken"), TOKEN)
        self.assertNotIn("x-transparentclassroommasqueradeid", recorded.headers)


class MissingTokenTests(unittest.TestCase):
    def test_exits_with_clear_error_when_token_missing(self) -> None:
        env = {k: v for k, v in os.environ.items() if k != "TC_API_TOKEN"}
        proc = subprocess.run(
            [sys.executable, "-m", "transparent_classroom_mcp"],
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("TC_API_TOKEN is not set", proc.stderr)


if __name__ == "__main__":
    unittest.main()
