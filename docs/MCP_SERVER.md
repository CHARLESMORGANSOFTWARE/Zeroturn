# MCP Server

ZeroTurn can run as a local stdio MCP server for Codex. This exposes the
deterministic fast paths as tools instead of requiring a shell gate in front of
Codex.

## Codex Config

For a source checkout:

```toml
[mcp_servers.zeroturn]
command = "python3"
args = ["-m", "zeroturn.mcp_server"]
cwd = "/absolute/path/to/Zeroturn"
```

For an installed package:

```toml
[mcp_servers.zeroturn]
command = "zeroturn-mcp"
```

The `zeroturn mcp` command is equivalent to `zeroturn-mcp`.

## Tools

- `zeroturn_parse`: parse an explicit request without side effects.
- `zeroturn_dispatch`: parse and dispatch an explicit request.
- `zeroturn_browser_open`: structured browser-open action.
- `zeroturn_file_create`: structured workspace-scoped file creation.
- `zeroturn_capabilities`: return the packaged app-control capability catalog.

Use `dry_run: true` when Codex should validate the action plan without opening
apps or writing files.

## Manual Smoke Test

```bash
python3 -m zeroturn.mcp_server
```

The process waits for MCP JSON-RPC messages on stdin and writes framed responses
on stdout. In normal use Codex owns that stdio session.
