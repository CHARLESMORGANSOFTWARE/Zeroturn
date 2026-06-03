from __future__ import annotations

import io
import tempfile
import unittest

from zeroturn.mcp_server import ZeroTurnMCPServer, _read_message, _write_message


class ZeroTurnMCPServerTests(unittest.TestCase):
    def test_initialize_and_list_tools(self) -> None:
        server = ZeroTurnMCPServer()

        initialize = server.handle(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2024-11-05"},
            }
        )
        assert initialize is not None
        self.assertEqual("zeroturn", initialize["result"]["serverInfo"]["name"])
        self.assertIn("tools", initialize["result"]["capabilities"])

        tools = server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        assert tools is not None
        names = {tool["name"] for tool in tools["result"]["tools"]}
        self.assertIn("zeroturn_parse", names)
        self.assertIn("zeroturn_dispatch", names)
        self.assertIn("zeroturn_browser_open", names)
        self.assertIn("zeroturn_file_create", names)

        ping = server.handle({"jsonrpc": "2.0", "id": 3, "method": "ping"})
        assert ping is not None
        self.assertEqual({}, ping["result"])

    def test_parse_and_file_create_tools(self) -> None:
        server = ZeroTurnMCPServer()
        with tempfile.TemporaryDirectory() as tmpdir:
            parsed = server.handle(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {
                        "name": "zeroturn_parse",
                        "arguments": {
                            "text": "open https://example.com in Safari",
                            "cwd": tmpdir,
                            "chat_id": 42,
                        },
                    },
                }
            )
            assert parsed is not None
            self.assertEqual("ok", parsed["result"]["structuredContent"]["status"])
            self.assertEqual("browser-open", parsed["result"]["structuredContent"]["request"]["action"])

            created = server.handle(
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {
                        "name": "zeroturn_file_create",
                        "arguments": {
                            "path": "report.md",
                            "body": "hello",
                            "cwd": tmpdir,
                            "chat_id": 42,
                            "dry_run": True,
                        },
                    },
                }
            )
            assert created is not None
            self.assertEqual("dry-run", created["result"]["structuredContent"]["status"])
            self.assertNotIn("isError", created["result"])

    def test_browser_tool_rejects_unsupported_url_scheme(self) -> None:
        server = ZeroTurnMCPServer()

        response = server.handle(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": "zeroturn_browser_open",
                    "arguments": {"url": "javascript:alert(1)"},
                },
            }
        )

        assert response is not None
        self.assertTrue(response["result"]["isError"])
        self.assertEqual("failed", response["result"]["structuredContent"]["status"])

    def test_stdio_content_length_framing_round_trips(self) -> None:
        stream = io.BytesIO()
        message = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}

        _write_message(stream, message)
        stream.seek(0)

        self.assertEqual(message, _read_message(stream))


if __name__ == "__main__":
    unittest.main()
