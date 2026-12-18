"""The single, GET-only HTTP path to the Transparent Classroom API.

`tc_http_get` is the only function in this package that touches the network.
It always uses GET, only requests allowlisted read paths, never follows
redirects (a redirect would carry the API token to another location) and never
sends the masquerade header.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

DEFAULT_BASE_URL = "https://www.transparentclassroom.com"
TIMEOUT_SECONDS = 30

# The documented read endpoints, numeric ids only.
NAMED_PATH_RE = re.compile(
    r"/api/v1/(?:"
    r"activity|children|classrooms|conference_reports|events|forms|form_templates"
    r"|levels|levels/by_date|online_applications|schools|sessions|users"
    r"|children/[0-9]+|forms/[0-9]+|lesson_sets/[0-9]+"
    r"|online_applications/[0-9]+|users/[0-9]+"
    r")\.json"
)
# Fallback pattern for tc_get: any other /api/v1/....json resource.
GENERIC_PATH_RE = re.compile(r"/api/v1/[a-z_]+(/[0-9]+)?(/[a-z_]+)?\.json")
DENIED_SEGMENTS = frozenset({"authenticate", "accept_application"})

PARAM_KEY_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]*(\[\])?")
DENIED_PARAMS = frozenset({"_method"})

_LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


class TCError(Exception):
    """A readable error safe to show to the agent (never contains the token)."""


class ConfigError(TCError):
    """Missing or invalid configuration."""


def get_config() -> tuple[str, str, str | None]:
    """Return (base_url, token, school_id) from the environment."""
    token = os.environ.get("TC_API_TOKEN", "").strip()
    if not token:
        raise ConfigError(
            "TC_API_TOKEN is not set. Get your token from "
            "https://www.transparentclassroom.com/api/v1/authenticate.json (see README) "
            "and set it as TC_API_TOKEN."
        )
    if any(c in token for c in "\r\n"):
        raise ConfigError("TC_API_TOKEN contains a line break; check the value.")

    school_id = os.environ.get("TC_SCHOOL_ID", "").strip() or None
    if school_id is not None and not re.fullmatch(r"[0-9]+", school_id):
        raise ConfigError("TC_SCHOOL_ID must be a numeric school id.")

    base_url = (os.environ.get("TC_BASE_URL", "").strip() or DEFAULT_BASE_URL).rstrip("/")
    parts = urllib.parse.urlsplit(base_url)
    if (
        parts.scheme not in ("https", "http")
        or not parts.hostname
        or parts.path
        or parts.query
        or parts.fragment
        or parts.username
        or parts.password
    ):
        raise ConfigError("TC_BASE_URL must look like https://host[:port] with no path.")
    if parts.scheme == "http" and parts.hostname not in _LOCAL_HOSTS:
        raise ConfigError("TC_BASE_URL must use https (plain http is only allowed for localhost).")
    return base_url, token, school_id


def check_path(path: Any, *, allow_generic: bool = False) -> str:
    """Return `path` if it is an allowed read path, otherwise raise TCError."""
    if isinstance(path, str):
        if NAMED_PATH_RE.fullmatch(path):
            return path
        if allow_generic and GENERIC_PATH_RE.fullmatch(path):
            segments = set(re.split(r"[/.]", path))
            if not segments & DENIED_SEGMENTS:
                return path
    shown = repr(path)
    if len(shown) > 120:
        shown = shown[:120] + "..."
    raise TCError(
        f"Refused path {shown}: only read-only Transparent Classroom paths of the form "
        "/api/v1/<resource>[/<numeric id>][/<sub_resource>].json are allowed."
    )


def encode_params(params: dict[str, Any] | None) -> str:
    """Encode query parameters; None values are dropped, lists repeat the key."""
    pairs: list[tuple[str, str]] = []
    for key, value in (params or {}).items():
        if value is None:
            continue
        if not isinstance(key, str) or not PARAM_KEY_RE.fullmatch(key) or key in DENIED_PARAMS:
            raise TCError(f"Refused query parameter name {key!r}.")
        values = value if isinstance(value, (list, tuple)) else [value]
        for item in values:
            if isinstance(item, bool):
                text = "true" if item else "false"
            elif isinstance(item, (int, float, str)):
                text = str(item)
            else:
                raise TCError(f"Unsupported value type for query parameter {key!r}.")
            pairs.append((key, text))
    return urllib.parse.urlencode(pairs)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse every redirect; urllib then raises HTTPError for the 3xx."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def _error_message(body: bytes) -> str:
    text = body.decode("utf-8", errors="replace").strip()
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    if isinstance(data, dict):
        for key in ("errors", "error", "message"):
            if key in data:
                value = data[key]
                if isinstance(value, list):
                    return "; ".join(str(v) for v in value)
                return str(value)
    if text.startswith("<"):
        return ""  # HTML error page, not useful to the agent
    return text


def tc_http_get(path: str, params: dict[str, Any] | None = None, *, allow_generic: bool = False) -> Any:
    """GET an allowlisted Transparent Classroom path and return the decoded JSON.

    This is the only function in the package that performs HTTP.
    """
    path = check_path(path, allow_generic=allow_generic)
    query = encode_params(params)
    base_url, token, school_id = get_config()

    url = base_url + path + (f"?{query}" if query else "")
    headers = {
        "X-TransparentClassroomToken": token,
        "Accept": "application/json",
        "User-Agent": "transparent-classroom-mcp",
    }
    if school_id is not None:
        headers["X-TransparentClassroomSchoolId"] = school_id
    request = urllib.request.Request(url, headers=headers, method="GET")

    try:
        with _OPENER.open(request, timeout=TIMEOUT_SECONDS) as response:
            body = response.read()
    except urllib.error.HTTPError as exc:
        with exc:
            status = exc.code
            if 300 <= status < 400:
                message = (
                    f"Transparent Classroom answered with a redirect (HTTP {status}); "
                    "redirects are not followed so the API token stays on the configured host."
                )
            else:
                detail = _error_message(exc.read(8192))[:300]
                message = f"Transparent Classroom returned HTTP {status} {exc.reason}"
                if detail:
                    message += f": {detail}"
        raise TCError(message.replace(token, "[redacted]")) from None
    except (urllib.error.URLError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise TCError(f"Could not reach Transparent Classroom: {reason}".replace(token, "[redacted]")) from None

    if not body.strip():
        return None
    try:
        return json.loads(body)
    except ValueError:
        raise TCError("Transparent Classroom returned a response that is not JSON.") from None
