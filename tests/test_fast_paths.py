from __future__ import annotations

import os
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from zeroturn import CapabilityCache, DesktopRequest, Profile, bundled_router_path, command_for_request, parse_local_app_request
from zeroturn import cli as zeroturn_cli
from zeroturn.app_control_router import run as app_control_router_run
from zeroturn.router import payload_succeeded, render_reply


class ZeroTurnFastPathTests(unittest.TestCase):
    def test_parser_wires_browser_open_and_file_create(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            profile = Profile(cwd=tmpdir)
            browser = parse_local_app_request("open https://example.com in Safari", profile, 42)
            self.assertIsNotNone(browser)
            assert browser is not None
            self.assertEqual("browser-open", browser.action)
            self.assertEqual("https://example.com", browser.url)
            self.assertEqual("Safari", browser.app)
            browser_command = command_for_request(browser, "/router.py")
            self.assertIn("browser.open", browser_command)
            self.assertIn("--url", browser_command)

            file_request = parse_local_app_request("create file report.md with body hello", profile, 42)
            self.assertIsNotNone(file_request)
            assert file_request is not None
            self.assertEqual("file-create", file_request.action)
            self.assertEqual("hello", file_request.body)
            expected_path = str(Path(tmpdir) / "zeroturn-artifacts" / "42" / "app-control" / "report.md")
            self.assertEqual(expected_path, file_request.output_path)
            file_command = command_for_request(file_request, "/router.py")
            self.assertIn("file.create", file_command)
            self.assertIn(file_request.output_path, file_command)

    def test_cache_reuses_short_lived_inspection(self) -> None:
        class FakeInspector:
            def __init__(self) -> None:
                self.calls = 0

            def inspect(self, profile: Profile, *, sections: tuple[str, ...]):
                self.calls += 1
                return {"profile": profile.name, "sections": sections, "calls": self.calls}

        cache = CapabilityCache(ttl_seconds=45)
        profile = Profile(cwd=os.getcwd())
        inspector = FakeInspector()

        first = cache.inspect(inspector, profile, ("skills", "apps"))
        second = cache.inspect(inspector, profile, ("apps", "skills"))
        third = cache.inspect(inspector, profile, ("skills", "apps"), force_refresh=True)

        self.assertEqual(first, second)
        self.assertNotEqual(first, third)
        self.assertEqual(2, inspector.calls)

    def test_opened_app_control_payload_is_successful(self) -> None:
        request = DesktopRequest(action="browser-open", url="https://example.com", app="Safari")
        payload = {"status": "opened", "confirmation": {"verified": True, "method": "open", "evidence": ["accepted"]}}

        self.assertTrue(payload_succeeded(payload))
        rendered = render_reply(request, payload)

        self.assertIn("Opened https://example.com.", rendered)
        self.assertIn("Confirmation: verified", rendered)

    def test_bundled_router_is_inside_installable_package(self) -> None:
        router_path = bundled_router_path()

        self.assertTrue(router_path.exists())
        self.assertIn("zeroturn", router_path.parts)
        self.assertIn("app_control_router", router_path.parts)

    def test_cli_returns_nonzero_when_dispatch_fails(self) -> None:
        payload = {"status": "unsupported", "error": "router missing"}

        with mock.patch.object(zeroturn_cli, "dispatch_request", return_value=payload):
            with contextlib.redirect_stdout(io.StringIO()):
                exit_code = zeroturn_cli.main(["dispatch", "open https://example.com in Safari"])

        self.assertEqual(1, exit_code)

    def test_app_control_router_returns_nonzero_when_blocked(self) -> None:
        stdout = io.StringIO()

        with contextlib.redirect_stdout(stdout):
            exit_code = app_control_router_run.main(["browser.open", "--provider", "macos", "--format", "json"])

        payload = json.loads(stdout.getvalue())
        self.assertEqual("blocked", payload["status"])
        self.assertEqual(1, exit_code)


if __name__ == "__main__":
    unittest.main()
