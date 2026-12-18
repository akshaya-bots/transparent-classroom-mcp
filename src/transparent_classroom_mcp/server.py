"""Read-only MCP server (stdio) exposing the Transparent Classroom GET endpoints."""

from __future__ import annotations

import json
import sys
from typing import Any, Literal

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from .client import ConfigError, TCError, get_config, tc_http_get

MAX_CHARS = 200_000
MAX_PAGES = 100

READ_ONLY = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=True,
)

mcp = FastMCP(
    "transparent-classroom",
    instructions=(
        "Read-only access to the Transparent Classroom API. Every tool only reads data; "
        "nothing can be created, changed or deleted. List tools are paged (page, per_page); "
        "set all_pages=true to fetch every page (capped at 100 pages)."
    ),
)

Role = Literal["teacher", "parent", "admin", "billing_manager", "family_member"]


def _to_text(data: Any, note: str = "") -> str:
    text = json.dumps(data, ensure_ascii=False)
    if len(text) > MAX_CHARS:
        text = (
            text[:MAX_CHARS]
            + f"\n\n[truncated: the response was {len(text)} characters; "
            "use page/per_page or narrower filters to see the rest]"
        )
    return text + note


def _get(path: str, params: dict[str, Any] | None = None) -> str:
    return _to_text(tc_http_get(path, params))


def _list(path: str, params: dict[str, Any], page: int, per_page: int, all_pages: bool) -> str:
    if page < 1 or per_page < 1:
        raise TCError("page and per_page must be at least 1.")
    if not all_pages:
        return _get(path, {**params, "page": page, "per_page": per_page})

    items: list[Any] = []
    previous: Any = None
    note = ""
    for number in range(page, page + MAX_PAGES):
        data = tc_http_get(path, {**params, "page": number, "per_page": per_page})
        if not isinstance(data, list):
            if number == page:
                return _to_text(data)
            break
        if data and data == previous:
            break  # the endpoint ignores paging and keeps returning the same list
        items.extend(data)
        if len(data) < per_page:
            break
        previous = data
    else:
        note = f"\n\n[stopped after {MAX_PAGES} pages; continue with page={page + MAX_PAGES}]"
    return _to_text(items, note)


# --- Named tools, one per documented GET endpoint -------------------------------------


@mcp.tool(annotations=READ_ONLY)
def tc_list_activity(
    child_id: int | None = None,
    classroom_id: int | None = None,
    only_photos: bool | None = None,
    only_portfolio: bool | None = None,
    date_start: str | None = None,
    date_end: str | None = None,
    page: int = 1,
    per_page: int = 50,
    all_pages: bool = False,
) -> str:
    """List activity (observations, photos, posts) for a child or a classroom.

    GET /api/v1/activity.json. Give child_id or classroom_id (one is required).
    date_start/date_end are YYYY-MM-DD. only_photos / only_portfolio filter the feed.
    """
    if child_id is None and classroom_id is None:
        raise TCError("tc_list_activity needs child_id or classroom_id.")
    params = {
        "child_id": child_id,
        "classroom_id": classroom_id,
        "only_photos": only_photos,
        "only_portfolio": only_portfolio,
        "date_start": date_start,
        "date_end": date_end,
    }
    return _list("/api/v1/activity.json", params, page, per_page, all_pages)


@mcp.tool(annotations=READ_ONLY)
def tc_list_children(
    classroom_id: int | None = None,
    session_id: int | None = None,
    only_current: bool | None = None,
    page: int = 1,
    per_page: int = 50,
    all_pages: bool = False,
) -> str:
    """List children, optionally filtered by classroom_id, session_id or only_current.

    GET /api/v1/children.json.
    """
    params = {"classroom_id": classroom_id, "session_id": session_id, "only_current": only_current}
    return _list("/api/v1/children.json", params, page, per_page, all_pages)


@mcp.tool(annotations=READ_ONLY)
def tc_get_child(child_id: int, as_of: str | None = None) -> str:
    """Get one child by id. as_of (YYYY-MM-DD) shows the record as of that date.

    GET /api/v1/children/<child_id>.json.
    """
    return _get(f"/api/v1/children/{int(child_id)}.json", {"as_of": as_of})


@mcp.tool(annotations=READ_ONLY)
def tc_list_classrooms(
    show_inactive: bool | None = None,
    page: int = 1,
    per_page: int = 50,
    all_pages: bool = False,
) -> str:
    """List classrooms. show_inactive=true includes inactive classrooms.

    GET /api/v1/classrooms.json.
    """
    return _list("/api/v1/classrooms.json", {"show_inactive": show_inactive}, page, per_page, all_pages)


@mcp.tool(annotations=READ_ONLY)
def tc_list_conference_reports(
    child_id: int | None = None,
    created_after: str | None = None,
    created_before: str | None = None,
    page: int = 1,
    per_page: int = 50,
    all_pages: bool = False,
) -> str:
    """List conference reports, optionally for one child and a creation date window (YYYY-MM-DD).

    GET /api/v1/conference_reports.json.
    """
    params = {"child_id": child_id, "created_after": created_after, "created_before": created_before}
    return _list("/api/v1/conference_reports.json", params, page, per_page, all_pages)


@mcp.tool(annotations=READ_ONLY)
def tc_list_events(
    child_id: int,
    date_start: str,
    date_end: str,
    page: int = 1,
    per_page: int = 50,
    all_pages: bool = False,
) -> str:
    """List attendance/sign-in events for a child between date_start and date_end (YYYY-MM-DD).

    GET /api/v1/events.json. All three filters are required.
    """
    params = {"child_id": child_id, "date_start": date_start, "date_end": date_end}
    return _list("/api/v1/events.json", params, page, per_page, all_pages)


@mcp.tool(annotations=READ_ONLY)
def tc_list_forms(
    form_template_id: int | None = None,
    child_id: int | None = None,
    created_before: str | None = None,
    created_after: str | None = None,
    page: int = 1,
    per_page: int = 50,
    all_pages: bool = False,
) -> str:
    """List submitted forms, filtered by template, child or creation dates (YYYY-MM-DD).

    GET /api/v1/forms.json.
    """
    params = {
        "form_template_id": form_template_id,
        "child_id": child_id,
        "created_before": created_before,
        "created_after": created_after,
    }
    return _list("/api/v1/forms.json", params, page, per_page, all_pages)


@mcp.tool(annotations=READ_ONLY)
def tc_get_form(form_id: int) -> str:
    """Get one submitted form by id.

    GET /api/v1/forms/<form_id>.json.
    """
    return _get(f"/api/v1/forms/{int(form_id)}.json")


@mcp.tool(annotations=READ_ONLY)
def tc_list_form_templates(page: int = 1, per_page: int = 50, all_pages: bool = False) -> str:
    """List form templates.

    GET /api/v1/form_templates.json.
    """
    return _list("/api/v1/form_templates.json", {}, page, per_page, all_pages)


@mcp.tool(annotations=READ_ONLY)
def tc_get_lesson_set(lesson_set_id: int, format: Literal["long", "short"] | None = None) -> str:
    """Get a lesson set (curriculum) by id. format is "long" or "short".

    GET /api/v1/lesson_sets/<id>.json.
    """
    return _get(f"/api/v1/lesson_sets/{int(lesson_set_id)}.json", {"format": format})


@mcp.tool(annotations=READ_ONLY)
def tc_list_levels(
    child_id: int,
    lesson_set_id: int | None = None,
    page: int = 1,
    per_page: int = 50,
    all_pages: bool = False,
) -> str:
    """List a child's current lesson levels (progress), optionally for one lesson set.

    GET /api/v1/levels.json. child_id is required.
    """
    params = {"child_id": child_id, "lesson_set_id": lesson_set_id}
    return _list("/api/v1/levels.json", params, page, per_page, all_pages)


@mcp.tool(annotations=READ_ONLY)
def tc_list_levels_by_date(
    child_id: int,
    date_start: str,
    date_end: str,
    page: int = 1,
    per_page: int = 50,
    all_pages: bool = False,
) -> str:
    """List a child's lesson level changes between date_start and date_end (YYYY-MM-DD).

    GET /api/v1/levels/by_date.json. All three filters are required.
    """
    params = {"child_id": child_id, "date_start": date_start, "date_end": date_end}
    return _list("/api/v1/levels/by_date.json", params, page, per_page, all_pages)


@mcp.tool(annotations=READ_ONLY)
def tc_list_online_applications(
    created_at: str | None = None,
    page: int = 1,
    per_page: int = 50,
    all_pages: bool = False,
) -> str:
    """List online (admissions) applications, optionally filtered by created_at.

    GET /api/v1/online_applications.json.
    """
    return _list("/api/v1/online_applications.json", {"created_at": created_at}, page, per_page, all_pages)


@mcp.tool(annotations=READ_ONLY)
def tc_get_online_application(application_id: int) -> str:
    """Get one online (admissions) application by id.

    GET /api/v1/online_applications/<id>.json.
    """
    return _get(f"/api/v1/online_applications/{int(application_id)}.json")


@mcp.tool(annotations=READ_ONLY)
def tc_list_schools(page: int = 1, per_page: int = 50, all_pages: bool = False) -> str:
    """List the schools this token can see.

    GET /api/v1/schools.json.
    """
    return _list("/api/v1/schools.json", {}, page, per_page, all_pages)


@mcp.tool(annotations=READ_ONLY)
def tc_list_sessions(page: int = 1, per_page: int = 50, all_pages: bool = False) -> str:
    """List school sessions (terms / school years).

    GET /api/v1/sessions.json.
    """
    return _list("/api/v1/sessions.json", {}, page, per_page, all_pages)


@mcp.tool(annotations=READ_ONLY)
def tc_list_users(
    classroom_id: int | None = None,
    roles: list[Role] | None = None,
    page: int = 1,
    per_page: int = 50,
    all_pages: bool = False,
) -> str:
    """List users (staff and families), optionally by classroom_id and roles.

    GET /api/v1/users.json. roles: any of teacher, parent, admin, billing_manager, family_member.
    """
    params = {"classroom_id": classroom_id, "roles[]": list(roles) if roles else None}
    return _list("/api/v1/users.json", params, page, per_page, all_pages)


@mcp.tool(annotations=READ_ONLY)
def tc_get_user(user_id: int) -> str:
    """Get one user by id.

    GET /api/v1/users/<id>.json.
    """
    return _get(f"/api/v1/users/{int(user_id)}.json")


# --- Fallback --------------------------------------------------------------------------


@mcp.tool(annotations=READ_ONLY)
def tc_get(path: str, params: dict[str, Any] | None = None) -> str:
    """Read any other Transparent Classroom resource with a GET request.

    path must look like /api/v1/<resource>[/<numeric id>][/<sub_resource>].json, with no
    query string; pass query parameters in params (lists repeat the key, e.g. {"roles[]": [...]}).
    Prefer the named tc_* tools when one exists.
    """
    return _to_text(tc_http_get(path, params, allow_generic=True))


def main() -> None:
    """Console entry point: check config, then serve MCP over stdio."""
    try:
        get_config()
    except ConfigError as exc:
        sys.exit(f"transparent-classroom-mcp: {exc}")
    mcp.run()


if __name__ == "__main__":
    main()
