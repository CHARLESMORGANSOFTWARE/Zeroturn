# Codex Automation

ZeroTurn runs automatically by sitting in front of Codex as a pre-model gate.

## Flow

1. User message arrives.
2. The bridge calls ZeroTurn parse.
3. If ZeroTurn returns a request, the bridge dispatches it directly.
4. If ZeroTurn returns `no_match`, the bridge starts the normal Codex turn.

## Python Integration

```python
from zeroturn import Profile, ZeroTurnBridge, render_reply


def handle_message(text: str, *, cwd: str, chat_id: int) -> str:
    bridge = ZeroTurnBridge(Profile(cwd=cwd), chat_id=chat_id)
    request = bridge.parse(text)
    if request is not None:
        payload = bridge.dispatch(request)
        return render_reply(request, payload)

    return run_codex_turn(text)
```

## Shell Gate

```bash
if zeroturn parse "$USER_TEXT" --cwd "$PWD" >/tmp/zeroturn.json; then
  zeroturn dispatch "$USER_TEXT" --cwd "$PWD" --reply
else
  codex "$USER_TEXT"
fi
```

This is the whole trick: obvious local actions get handled without a model
round trip, and everything else still goes to Codex.

## MCP Mode

For Codex tool use, run ZeroTurn as a local stdio MCP server:

```toml
[mcp_servers.zeroturn]
command = "python3"
args = ["-m", "zeroturn.mcp_server"]
cwd = "/absolute/path/to/Zeroturn"
```

This does not replace the pre-model shell gate above; it gives Codex explicit
tools it can call during a model turn. See `docs/MCP_SERVER.md` for the tool
list.
