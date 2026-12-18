# transparent-classroom-mcp

A read-only [MCP](https://modelcontextprotocol.io) server for the [Transparent Classroom](https://www.transparentclassroom.com) API.
It lets an AI agent (Hermes Agent, Claude Desktop, or any MCP client) read a school's Transparent Classroom data
with an API token. It cannot change anything.

## What it can read

Everything the public API exposes for reading: schools, sessions, classrooms, children (list and full record),
staff and parent users, observations and photos (activity), daily events (attendance, naps and so on), lesson sets,
lesson levels, forms and form templates, conference reports, and online applications. A fallback tool, `tc_get`,
reads any other `/api/v1/....json` resource.

## Why it can't write

- One function makes every HTTP request, and its method is hard-coded to `GET`.
- Each path is checked against an allowlist before anything is sent. The API's write endpoints (editing a child,
  submitting or accepting an application) and the login endpoint are refused.
- Redirects are not followed, so the token is never sent to another host.
- The masquerade header (acting as another user) is never sent.
- Every tool is marked read-only for the MCP client.
- The tests run every tool against a fake server and fail if it ever receives anything other than `GET`.

Your token still has whatever rights your Transparent Classroom account has. This server only refuses to use the
write side.

## 1. Get your API token

Use an admin or teacher account. Run this once in a terminal, replacing the email and password:

```bash
curl -u 'you@school.org:YOUR_PASSWORD' https://www.transparentclassroom.com/api/v1/authenticate.json
```

Copy the `api_token` value from the reply. Treat it like a password. If you sign in to Transparent Classroom with
Google, set a password on the account first, or ask Transparent Classroom support for a token.

## 2. Add it to your agent

The server runs with [uv](https://docs.astral.sh/uv/); nothing else needs installing.

### Hermes Agent

```bash
hermes mcp add transparent-classroom \
  --env TC_API_TOKEN=YOUR_TOKEN \
  --command uvx \
  --args --from git+https://github.com/akshaya-bots/transparent-classroom-mcp transparent-classroom-mcp
```

Or in `~/.hermes/config.yaml`, with the token kept in `~/.hermes/.env` as `TC_API_TOKEN`:

```yaml
mcp_servers:
  transparent-classroom:
    command: uvx
    args: ["--from", "git+https://github.com/akshaya-bots/transparent-classroom-mcp", "transparent-classroom-mcp"]
    env:
      TC_API_TOKEN: "${TC_API_TOKEN}"
```

Then start a new chat (or run `/reload mcp`) and ask: "List our Transparent Classroom classrooms."

### Claude Desktop and other MCP clients

```json
{
  "mcpServers": {
    "transparent-classroom": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/akshaya-bots/transparent-classroom-mcp", "transparent-classroom-mcp"],
      "env": { "TC_API_TOKEN": "YOUR_TOKEN" }
    }
  }
}
```

## Settings

| Variable | Required | Meaning |
|---|---|---|
| `TC_API_TOKEN` | yes | Your Transparent Classroom API token |
| `TC_SCHOOL_ID` | no | For network admins: read one school in the network |
| `TC_BASE_URL` | no | Defaults to `https://www.transparentclassroom.com` (tests point it at a fake server) |

## Privacy

Transparent Classroom holds children's records: names, birth dates, allergies, family details. Whatever the agent
reads goes to the AI model it runs on. Pick a model provider you are comfortable sending that to.

## Development

```bash
uv run python -m unittest discover -s tests -v
```

Not affiliated with Transparent Classroom. MIT licensed.
