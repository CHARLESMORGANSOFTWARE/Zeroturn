from __future__ import annotations

import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any, BinaryIO, Mapping, Optional
from urllib.parse import urlparse

from .intents import resolve_file_create_path
from .models import DesktopRequest, Profile
from .router import bundled_router_path, dispatch_request, payload_succeeded, render_reply
from .bridge import ZeroTurnBridge


SERVER_NAME = "zeroturn"
SERVER_VERSION = "0.1.0"
DEFAULT_PROTOCOL_VERSION = "2024-11-05"


def _schema(properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": properties,
        "required": required,
    }


def _common_context_properties() -> dict[str, Any]:
    return {
        "cwd": {
            "type": "string",
            "description": "Workspace directory used to resolve relative output paths.",
            "default": ".",
        },
        "chat_id": {
            "type": "integer",
            "description": "Conversation id used when ZeroTurn places generated artifacts under zeroturn-artifacts.",
            "default": 0,
        },
        "add_dirs": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Additional allowed workspace roots for file creation.",
            "default": [],
        },
    }


TOOLS: list[dict[str, Any]] = [
    {
        "name": "zeroturn_parse",
        "description": "Parse an explicit, parameter-complete user request into a ZeroTurn fast-path action without side effects.",
        "inputSchema": _schema(
            {
                "text": {"type": "string", "description": "User request to parse."},
                **_common_context_properties(),
            },
            ["text"],
        ),
    },
    {
        "name": "zeroturn_dispatch",
        "description": "Parse and dispatch an explicit ZeroTurn fast-path request through the local app-control router.",
        "inputSchema": _schema(
            {
                "text": {"type": "string", "description": "User request to parse and dispatch."},
                "dry_run": {"type": "boolean", "description": "Validate the action without side effects.", "default": False},
                "reply": {"type": "boolean", "description": "Include the chat-style ZeroTurn reply text.", "default": False},
                **_common_context_properties(),
            },
            ["text"],
        ),
    },
    {
        "name": "zeroturn_browser_open",
        "description": "Open a URL in the default browser or a named local browser.",
        "inputSchema": _schema(
            {
                "url": {"type": "string", "description": "HTTP, HTTPS, or file URL to open."},
                "app": {"type": "string", "description": "Optional browser app name, such as Safari.", "default": ""},
                "dry_run": {"type": "boolean", "description": "Validate the open request without side effects.", "default": False},
            },
            ["url"],
        ),
    },
    {
        "name": "zeroturn_file_create",
        "description": "Create a local text file under the workspace or an explicitly allowed additional directory.",
        "inputSchema": _schema(
            {
                "path": {"type": "string", "description": "Target file path. Bare filenames are placed under zeroturn-artifacts."},
                "body": {"type": "string", "description": "File contents.", "default": ""},
                "dry_run": {"type": "boolean", "description": "Validate the file write without side effects.", "default": False},
                **_common_context_properties(),
            },
            ["path"],
        ),
    },
    {
        "name": "zeroturn_capabilities",
        "description": "Return the packaged app-control-router capability catalog.",
        "inputSchema": _schema({}, []),
    },
]


def _as_bool(value: object, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value)


def _as_int(value: object, default: int = 0) -> int:
    try:
        return int(value)  # type: ignore[arg-type]
    except Exception:
        return default


def _profile(args: Mapping[str, Any]) -> Profile:
    raw_add_dirs = args.get("add_dirs", [])
    add_dirs = tuple(str(item) for item in raw_add_dirs) if isinstance(raw_add_dirs, list) else ()
    return Profile(cwd=str(args.get("cwd") or "."), add_dirs=add_dirs)


def _json_tool_result(payload: Mapping[str, Any], *, is_error: bool = False) -> dict[str, Any]:
    text = json.dumps(payload, indent=2, sort_keys=True, default=str)
    result: dict[str, Any] = {"content": [{"type": "text", "text": text}], "structuredContent": dict(payload)}
    if is_error:
        result["isError"] = True
    return result


def _parse(args: Mapping[str, Any]) -> tuple[dict[str, Any], bool]:
    bridge = ZeroTurnBridge(_profile(args), chat_id=_as_int(args.get("chat_id"), 0))
    request = bridge.parse(str(args.get("text") or ""))
    if request is None:
        return {"status": "no_match"}, False
    return {"status": "ok", "request": asdict(request)}, False


def _dispatch(args: Mapping[str, Any]) -> tuple[dict[str, Any], bool]:
    bridge = ZeroTurnBridge(_profile(args), chat_id=_as_int(args.get("chat_id"), 0))
    request = bridge.parse(str(args.get("text") or ""))
    if request is None:
        return {"status": "no_match"}, False
    payload = dict(dispatch_request(request, dry_run=_as_bool(args.get("dry_run"))))
    if _as_bool(args.get("reply")):
        payload["reply"] = render_reply(request, payload)
    return payload, not payload_succeeded(payload)


def _browser_open(args: Mapping[str, Any]) -> tuple[dict[str, Any], bool]:
    url = str(args.get("url") or "")
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https", "file"} or (parsed.scheme in {"http", "https"} and not parsed.netloc):
        return {"status": "failed", "error": "zeroturn_browser_open requires an http, https, or file URL"}, True
    request = DesktopRequest(
        action="browser-open",
        app=str(args.get("app") or ""),
        url=url,
        original_text=f"open {url}",
    )
    payload = dict(dispatch_request(request, dry_run=_as_bool(args.get("dry_run"))))
    return payload, not payload_succeeded(payload)


def _file_create(args: Mapping[str, Any]) -> tuple[dict[str, Any], bool]:
    profile = _profile(args)
    output_path = resolve_file_create_path(profile, _as_int(args.get("chat_id"), 0), str(args.get("path") or ""))
    request = DesktopRequest(
        action="file-create",
        title=Path(output_path).name if output_path else "",
        body=str(args.get("body") or ""),
        output_path=output_path,
        original_text=f"create file {args.get('path') or ''}",
    )
    payload = dict(dispatch_request(request, dry_run=_as_bool(args.get("dry_run"))))
    return payload, not payload_succeeded(payload)


def _capability_payload() -> tuple[dict[str, Any], bool]:
    path = bundled_router_path().parent / "capabilities.json"
    return {"status": "ok", "capabilities": json.loads(path.read_text(encoding="utf-8"))}, False


def call_tool(name: str, arguments: Optional[Mapping[str, Any]] = None) -> dict[str, Any]:
    args = arguments or {}
    if name == "zeroturn_parse":
        payload, is_error = _parse(args)
    elif name == "zeroturn_dispatch":
        payload, is_error = _dispatch(args)
    elif name == "zeroturn_browser_open":
        payload, is_error = _browser_open(args)
    elif name == "zeroturn_file_create":
        payload, is_error = _file_create(args)
    elif name == "zeroturn_capabilities":
        payload, is_error = _capability_payload()
    else:
        payload, is_error = {"status": "failed", "error": f"unknown ZeroTurn MCP tool: {name}"}, True
    return _json_tool_result(payload, is_error=is_error)


class ZeroTurnMCPServer:
    def __init__(self) -> None:
        self.protocol_version = DEFAULT_PROTOCOL_VERSION

    def handle(self, message: Mapping[str, Any]) -> Optional[dict[str, Any]]:
        method = str(message.get("method") or "")
        request_id = message.get("id")
        if request_id is None:
            return None

        try:
            result = self._handle_method(method, message.get("params") if isinstance(message.get("params"), Mapping) else {})
            return {"jsonrpc": "2.0", "id": request_id, "result": result}
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {"code": -32603, "message": str(exc) or exc.__class__.__name__},
            }

    def _handle_method(self, method: str, params: Mapping[str, Any]) -> dict[str, Any]:
        if method == "initialize":
            requested_version = str(params.get("protocolVersion") or "").strip()
            if requested_version:
                self.protocol_version = requested_version
            return {
                "protocolVersion": self.protocol_version,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
            }
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": TOOLS}
        if method == "tools/call":
            name = str(params.get("name") or "")
            arguments = params.get("arguments")
            if not isinstance(arguments, Mapping):
                arguments = {}
            return call_tool(name, arguments)
        if method in {"resources/list", "prompts/list"}:
            return {method.split("/", 1)[0]: []}
        raise ValueError(f"unsupported MCP method: {method}")


def _read_message(input_stream: BinaryIO) -> Optional[dict[str, Any]]:
    headers: dict[str, str] = {}
    while True:
        line = input_stream.readline()
        if not line:
            return None
        if line in {b"\r\n", b"\n"}:
            break
        raw = line.decode("ascii", errors="replace").strip()
        if ":" in raw:
            key, value = raw.split(":", 1)
            headers[key.lower()] = value.strip()

    content_length = int(headers.get("content-length", "0") or "0")
    if content_length <= 0:
        return None
    body = input_stream.read(content_length)
    if not body:
        return None
    payload = json.loads(body.decode("utf-8"))
    return payload if isinstance(payload, dict) else None


def _write_message(output_stream: BinaryIO, message: Mapping[str, Any]) -> None:
    body = json.dumps(message, separators=(",", ":"), sort_keys=True).encode("utf-8")
    output_stream.write(f"Content-Length: {len(body)}\r\n\r\n".encode("ascii"))
    output_stream.write(body)
    output_stream.flush()


def run_stdio(input_stream: BinaryIO, output_stream: BinaryIO) -> int:
    server = ZeroTurnMCPServer()
    while True:
        message = _read_message(input_stream)
        if message is None:
            return 0
        response = server.handle(message)
        if response is not None:
            _write_message(output_stream, response)


def main() -> int:
    return run_stdio(sys.stdin.buffer, sys.stdout.buffer)


if __name__ == "__main__":
    raise SystemExit(main())
