"""Tool-level tests against a local fake Transparent Classroom server."""

from __future__ import annotations

import asyncio
import json
import os
import re
import unittest
from pathlib import Path
from unittest import mock

from _fake_tc import FakeTC

from transparent_classroom_mcp import server
from transparent_classroom_mcp.client import TCError

TOKEN = "test-token-1234567890"
SRC_DIR = Path(server.__file__).resolve().parent

# (tool name, kwargs, expected path, expected query subset)
NAMED_CASES = [
    ("tc_list_activity", {"child_id": 7, "only_photos": True, "date_start": "2026-01-01", "date_end": "2026-01-31"},
     "/api/v1/activity.json", {"child_id": ["7"], "only_photos": ["true"], "date_start": ["2026-01-01"], "date_end": ["2026-01-31"]}),
    ("tc_list_children", {"classroom_id": 3, "only_current": True},
     "/api/v1/children.json", {"classroom_id": ["3"], "only_current": ["true"]}),
    ("tc_get_child", {"child_id": 42, "as_of": "2026-02-01"},
     "/api/v1/children/42.json", {"as_of": ["2026-02-01"]}),
    ("tc_list_classrooms", {"show_inactive": True},
     "/api/v1/classrooms.json", {"show_inactive": ["true"]}),
    ("tc_list_conference_reports", {"child_id": 5, "created_after": "2026-01-01"},
     "/api/v1/conference_reports.json", {"child_id": ["5"], "created_after": ["2026-01-01"]}),
    ("tc_list_events", {"child_id": 5, "date_start": "2026-01-01", "date_end": "2026-01-02"},
     "/api/v1/events.json", {"child_id": ["5"], "date_start": ["2026-01-01"], "date_end": ["2026-01-02"]}),
    ("tc_list_forms", {"form_template_id": 9, "child_id": 5},
     "/api/v1/forms.json", {"form_template_id": ["9"], "child_id": ["5"]}),
    ("tc_get_form", {"form_id": 11}, "/api/v1/forms/11.json", {}),
    ("tc_list_form_templates", {}, "/api/v1/form_templates.json", {"page": ["1"], "per_page": ["50"]}),
    ("tc_get_lesson_set", {"lesson_set_id": 12, "format": "short"},
     "/api/v1/lesson_sets/12.json", {"format": ["short"]}),
    ("tc_list_levels", {"child_id": 5, "lesson_set_id": 12},
     "/api/v1/levels.json", {"child_id": ["5"], "lesson_set_id": ["12"]}),
    ("tc_list_levels_by_date", {"child_id": 5, "date_start": "2026-01-01", "date_end": "2026-03-01"},
     "/api/v1/levels/by_date.json", {"child_id": ["5"], "date_start": ["2026-01-01"], "date_end": ["2026-03-01"]}),
    ("tc_list_online_applications", {"created_at": "2026-01-01"},
     "/api/v1/online_applications.json", {"created_at": ["2026-01-01"]}),
    ("tc_get_online_application", {"application_id": 77}, "/api/v1/online_applications/77.json", {}),
    ("tc_list_schools", {}, "/api/v1/schools.json", {}),
    ("tc_list_sessions", {}, "/api/v1/sessions.json", {}),
    ("tc_list_users", {"classroom_id": 3, "roles": ["teacher", "parent"]},
     "/api/v1/users.json", {"classroom_id": ["3"], "roles[]": ["teacher", "parent"]}),
    ("tc_get_user", {"user_id": 8}, "/api/v1/users/8.json", {}),
]

REFUSED_PATHS = [
    "/api/v1/online_applications/5/accept_application.json",
    "/api/v1/authenticate.json",
    "/api/v1/../admin.json",
    "/api/v1/children/../../secret.json",
    "/api/v1/children.json?x=1",
    "/api/v1/children.json?x=",
    "http://evil.example/api/v1/children.json",
    "//evil.example/api/v1/children.json",
    "/api/v1/children",
    "/api/v1/children.xml",
    "/api/v1/children.json\n",
    "/api/v2/children.json",
    "",
]


class FakeServerTestCase(unittest.TestCase):
    school_id: str | None = None

    def setUp(self) -> None:
        self.fake = FakeTC().start()
        self.addCleanup(self.fake.stop)
        env = {"TC_API_TOKEN": TOKEN, "TC_BASE_URL": self.fake.url}
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("TC_SCHOOL_ID", None)
        if self.school_id is not None:
            os.environ["TC_SCHOOL_ID"] = self.school_id

    def tearDown(self) -> None:
        # Whole-run guarantee: no test may ever cause anything but a GET.
        self.assertEqual({r.method for r in self.fake.requests} - {"GET"}, set())

    def assert_headers(self, recorded) -> None:
        headers = recorded.headers
        self.assertEqual(headers.get("x-transparentclassroomtoken"), TOKEN)
        self.assertNotIn("x-transparentclassroommasqueradeid", headers)
        if self.school_id is None:
            self.assertNotIn("x-transparentclassroomschoolid", headers)
        else:
            self.assertEqual(headers.get("x-transparentclassroomschoolid"), self.school_id)


class NamedToolTests(FakeServerTestCase):
    def test_cases_cover_every_named_tool(self) -> None:
        names = {t.name for t in asyncio.run(server.mcp.list_tools())}
        self.assertEqual({c[0] for c in NAMED_CASES}, names - {"tc_get"})

    def test_every_named_tool_hits_the_right_path_with_get(self) -> None:
        for name, kwargs, path, query in NAMED_CASES:
            with self.subTest(tool=name):
                self.fake.requests.clear()
                json.loads(getattr(server, name)(**kwargs))
                self.assertEqual(len(self.fake.requests), 1)
                recorded = self.fake.requests[0]
                self.assertEqual(recorded.method, "GET")
                self.assertEqual(recorded.path, path)
                for key, value in query.items():
                    self.assertEqual(recorded.query.get(key), value)
                self.assert_headers(recorded)

    def test_tc_get_hits_the_right_path_with_get(self) -> None:
        for path in ("/api/v1/schools.json", "/api/v1/children/5/photos.json", "/api/v1/widgets.json"):
            with self.subTest(path=path):
                self.fake.requests.clear()
                server.tc_get(path, {"child_id": 5, "roles[]": ["teacher", "admin"]})
                recorded = self.fake.requests[0]
                self.assertEqual((recorded.method, recorded.path), ("GET", path))
                self.assertEqual(recorded.query["child_id"], ["5"])
                self.assertEqual(recorded.query["roles[]"], ["teacher", "admin"])
                self.assert_headers(recorded)

    def test_activity_requires_child_or_classroom(self) -> None:
        with self.assertRaises(TCError):
            server.tc_list_activity()
        self.assertEqual(self.fake.requests, [])


class SchoolHeaderTests(NamedToolTests):
    """Re-run the named-tool tests with TC_SCHOOL_ID set."""

    school_id = "314"


class RefusalTests(FakeServerTestCase):
    def test_tc_get_refuses_bad_paths_without_any_request(self) -> None:
        for path in REFUSED_PATHS:
            with self.subTest(path=path):
                with self.assertRaises(TCError):
                    server.tc_get(path)
        self.assertEqual(self.fake.requests, [])

    def test_tc_get_refuses_method_override_param(self) -> None:
        with self.assertRaises(TCError):
            server.tc_get("/api/v1/children/5.json", {"_method": "patch"})
        self.assertEqual(self.fake.requests, [])

    def test_redirect_is_not_followed(self) -> None:
        self.fake.routes["/api/v1/schools.json"] = (
            302, {"Location": self.fake.url + "/api/v1/sessions.json"}, b"")
        with self.assertRaises(TCError) as ctx:
            server.tc_list_schools()
        self.assertIn("redirect", str(ctx.exception))
        self.assertEqual([r.path for r in self.fake.requests], ["/api/v1/schools.json"])

    def test_http_error_is_short_and_has_no_token(self) -> None:
        self.fake.routes["/api/v1/children/9.json"] = (
            401, {"Content-Type": "application/json"}, b'{"errors": ["Invalid token"]}')
        with self.assertRaises(TCError) as ctx:
            server.tc_get_child(9)
        message = str(ctx.exception)
        self.assertIn("401", message)
        self.assertIn("Invalid token", message)
        self.assertNotIn(TOKEN, message)


class PagingTests(FakeServerTestCase):
    def test_all_pages_stops_at_short_page(self) -> None:
        self.fake.total_items = 7
        result = json.loads(server.tc_list_children(per_page=3, all_pages=True))
        self.assertEqual([item["id"] for item in result], list(range(1, 8)))
        self.assertEqual([r.query["page"] for r in self.fake.requests], [["1"], ["2"], ["3"]])


class SourceTests(unittest.TestCase):
    def test_source_has_no_write_method_strings(self) -> None:
        for file in SRC_DIR.glob("*.py"):
            with self.subTest(file=file.name):
                self.assertIsNone(re.search(r"\b(POST|PUT|PATCH|DELETE)\b", file.read_text()))

    def test_only_client_module_does_networking(self) -> None:
        for file in SRC_DIR.glob("*.py"):
            text = file.read_text()
            uses_network = re.search(r"urllib\.request|http\.client|\bsocket\b|urlopen", text)
            with self.subTest(file=file.name):
                if file.name == "client.py":
                    self.assertEqual(text.count(".open("), 1)
                else:
                    self.assertIsNone(uses_network)


if __name__ == "__main__":
    unittest.main()
