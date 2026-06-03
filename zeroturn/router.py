from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Mapping, Optional, Union

from .models import DesktopRequest

SUCCESS_STATUSES = {"ok", "opened", "created", "dry-run"}


def repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def bundled_router_path() -> Path:
    return Path(__file__).resolve().parent / "app_control_router" / "run.py"


def command_for_request(request: DesktopRequest, entrypoint: Optional[Union[os.PathLike[str], str]] = None) -> list[str]:
    action_map = {
        "activate": "app.open",
        "browser-open": "browser.open",
        "file-create": "file.create",
    }
    action = action_map.get(request.action, request.action)
    command = [sys.executable or "python3", str(entrypoint or bundled_router_path()), action, "--format", "json"]
    if request.action == "activate":
        command.extend(["--app", request.app])
    elif request.action == "browser-open":
        command.extend(["--url", request.url])
        if request.app:
            command.extend(["--app", request.app])
    elif request.action == "file-create":
        command.extend(["--path", request.output_path, "--body", request.body])
    return command


def _error_payload(action: str, error: str) -> dict[str, object]:
    return {
        "tool": "app-control-router",
        "display_name": "App Control Router",
        "action": action,
        "status": "failed",
        "error": error,
    }


def _load_payload(stdout: str) -> Mapping[str, object]:
    try:
        payload = json.loads(str(stdout or "").strip())
    except Exception:
        return {}
    return payload if isinstance(payload, Mapping) else {}


def dispatch_request(
    request: DesktopRequest,
    *,
    entrypoint: Optional[Union[os.PathLike[str], str]] = None,
    dry_run: bool = False,
    timeout_s: float = 90.0,
) -> Mapping[str, object]:
    if not request.ready:
        return _error_payload(request.action or "app-control", "request is missing required parameters")
    router = Path(entrypoint or bundled_router_path())
    if not router.exists():
        return _error_payload(request.action, f"app-control-router not found at {router}")

    command = command_for_request(request, router)
    if dry_run:
        command.append("--dry-run")

    try:
        result = subprocess.run(
            command,
            cwd=str(repo_root()),
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        return _error_payload(request.action, f"router timed out after {timeout_s}s: {exc}")

    payload = _load_payload(result.stdout)
    if payload:
        return payload
    detail = (result.stderr or result.stdout or f"exit code {result.returncode}").strip()
    return _error_payload(request.action, f"router failed: {detail}")


def payload_succeeded(payload: Mapping[str, object]) -> bool:
    status = str(payload.get("status", "") or "").strip().lower()
    return status in SUCCESS_STATUSES


def _confirmation_lines(payload: Mapping[str, object]) -> list[str]:
    confirmation = payload.get("confirmation")
    if not isinstance(confirmation, Mapping):
        return []
    evidence = confirmation.get("evidence")
    evidence_rows = [str(item).strip() for item in evidence if str(item or "").strip()] if isinstance(evidence, list) else []
    method = str(confirmation.get("method") or "").strip()
    confidence = str(confirmation.get("confidence") or "").strip()
    status = str(confirmation.get("status") or "").strip()
    verified = bool(confirmation.get("verified"))
    label = "verified" if verified else (status or "unverified")
    heading = f"Confirmation: {label}"
    details = []
    if method:
        details.append(f"method={method}")
    if confidence:
        details.append(f"confidence={confidence}")
    if details:
        heading += f" ({', '.join(details)})"
    lines = [heading]
    lines.extend(f"- {row}" for row in evidence_rows[:3])
    note = str(confirmation.get("note") or "").strip()
    if note:
        lines.append(f"Note: {note}")
    return lines


def render_reply(request: DesktopRequest, payload: Mapping[str, object]) -> str:
    if payload_succeeded(payload):
        status = str(payload.get("status", "") or "").strip().lower()
        prefix = "Dry-run prepared" if status == "dry-run" else "Created"
        if request.action == "browser-open":
            lines = [f"Opened {request.url}."]
            if request.app:
                lines.append(f"Browser: {request.app}")
        elif request.action == "file-create":
            target_path = str(payload.get("target_path") or request.output_path or "").strip()
            lines = [f"{prefix} local file.", f"Path: {target_path or request.output_path}"]
        elif request.action == "activate":
            lines = [f"Opened {request.app}."]
        else:
            lines = [f"{prefix} {request.action}."]
        confirmation = _confirmation_lines(payload)
        if confirmation:
            lines.append("")
            lines.extend(confirmation)
        return "\n".join(lines)

    error = str(payload.get("error", "") or "app control failed").strip()
    return f"[zeroturn error] {request.action} failed: {error}"
