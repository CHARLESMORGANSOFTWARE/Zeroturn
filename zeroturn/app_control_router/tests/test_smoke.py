#!/usr/bin/env python3
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

TOOL_DIR = Path(__file__).resolve().parents[1]
ENTRYPOINT = TOOL_DIR / "run.py"


def _current_provider() -> str:
    if sys.platform == "darwin":
        return "macos"
    if sys.platform.startswith("win"):
        return "windows"
    return "linux"


def _run(*args: str, check: bool = True) -> dict[str, object]:
    result = subprocess.run(
        [sys.executable, str(ENTRYPOINT), *args, "--format", "json"],
        capture_output=True,
        text=True,
        check=False,
    )
    if check and result.returncode != 0:
        raise subprocess.CalledProcessError(result.returncode, result.args, result.stdout, result.stderr)
    return json.loads(result.stdout)


def main() -> int:
    spec = importlib.util.spec_from_file_location("app_control_router_run", ENTRYPOINT)
    if spec is None or spec.loader is None:
        raise SystemExit("Failed to load app-control-router module.")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)

    capabilities = _run("capabilities")
    if capabilities.get("tool") != "app-control-router":
        raise SystemExit("Unexpected tool name in capabilities output.")
    if "email.send" not in capabilities.get("capabilities", {}):
        raise SystemExit("capabilities output did not include email.send.")

    native_provider = _current_provider()
    preflight = _run("preflight", "--provider", native_provider)
    if preflight.get("provider") != native_provider:
        raise SystemExit(f"provider override did not select {native_provider}.")
    if "checks" not in preflight:
        raise SystemExit("preflight did not include checks.")

    email = _run(
        "email.send",
        "--provider",
        "linux",
        "--to",
        "user@example.com",
        "--subject",
        "Smoke Subject",
        "--body",
        "Smoke body.",
        "--dry-run",
    )
    if email.get("status") != "dry-run":
        raise SystemExit("email dry-run did not return dry-run.")
    email_confirmation = email.get("confirmation")
    if not isinstance(email_confirmation, dict) or email_confirmation.get("status") != "dry-run":
        raise SystemExit("email dry-run did not include a dry-run confirmation block.")

    with tempfile.TemporaryDirectory() as tmpdir:
        report = Path(tmpdir) / "airgap.json"
        airgap = _run(
            "airgap.verify",
            "--provider",
            native_provider,
            "--path",
            str(report),
            "--dry-run",
            check=False,
        )
        report_payload = json.loads(report.read_text(encoding="utf-8"))
        if airgap.get("action") != "airgap.verify" or report_payload.get("action") != "airgap.verify":
            raise SystemExit("airgap.verify did not preserve the action in output/report.")
        if "provider_recipe" not in report_payload or "workflow_checks" not in report_payload:
            raise SystemExit("airgap.verify report did not include the OS provider recipe and workflow checks.")

    note = _run(
        "notes.create",
        "--provider",
        "windows",
        "--title",
        "Smoke Note",
        "--body",
        "Smoke body.",
        "--dry-run",
    )
    if note.get("status") != "dry-run":
        raise SystemExit("notes dry-run did not return dry-run.")

    with tempfile.TemporaryDirectory() as tmpdir:
        target = Path(tmpdir) / "router-file.txt"
        file_payload = _run(
            "file.create",
            "--provider",
            native_provider,
            "--path",
            str(target),
            "--body",
            "router smoke",
        )
        if file_payload.get("status") != "created" or not target.exists():
            raise SystemExit("file.create did not create the target file.")
        file_confirmation = file_payload.get("confirmation")
        if not isinstance(file_confirmation, dict) or file_confirmation.get("status") != "verified":
            raise SystemExit("file.create did not include verified filesystem confirmation.")

    with tempfile.TemporaryDirectory() as tmpdir:
        report = Path(tmpdir) / "apps-verify.json"
        verify_payload = _run(
            "apps.verify",
            "--provider",
            native_provider,
            "--path",
            str(report),
        )
        report_payload = json.loads(report.read_text(encoding="utf-8"))
        for key in ("tool", "provider", "platform", "status", "count", "verified", "report_path"):
            if key not in report_payload:
                raise SystemExit(f"apps.verify report did not include {key}.")
        if report_payload.get("provider") != native_provider or verify_payload.get("provider") != native_provider:
            raise SystemExit("apps.verify report did not preserve provider metadata.")
        if not isinstance(report_payload.get("confirmation"), dict):
            raise SystemExit("apps.verify report did not include confirmation metadata.")

    print("smoke ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
