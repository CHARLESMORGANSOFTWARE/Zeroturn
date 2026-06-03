from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Union

PROVIDER = "macos"


def _run(command: list[str], *, timeout_s: float = 30.0) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, capture_output=True, text=True, timeout=timeout_s, check=False)


def _desktop_control_path(tool_dir: Path) -> Path:
    return tool_dir.parent / "desktop-control-lite" / "run.py"


def _load_json(stdout: str) -> dict[str, Any]:
    try:
        payload = json.loads(str(stdout or "").strip())
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def _safe_exists(path: Union[str, Path]) -> bool:
    try:
        return Path(path).exists()
    except OSError:
        return False


def _installed_apps() -> list[dict[str, str]]:
    roots = [
        Path("/Applications"),
        Path.home() / "Applications",
        Path("/System/Applications"),
        Path("/System/Applications/Utilities"),
        Path("/System/Library/CoreServices/Applications"),
    ]
    seen: set[str] = set()
    apps: list[dict[str, str]] = []
    for root in roots:
        if not root.exists():
            continue
        for current, dirs, _files in os.walk(root):
            kept_dirs = []
            for dirname in dirs:
                candidate = Path(current) / dirname
                if dirname.endswith(".app"):
                    resolved = str(candidate.resolve())
                    if resolved not in seen:
                        seen.add(resolved)
                        apps.append(
                            {
                                "name": candidate.stem,
                                "bundle": dirname,
                                "path": resolved,
                                "root": str(root),
                            }
                        )
                    continue
                kept_dirs.append(dirname)
            dirs[:] = kept_dirs
    return sorted(apps, key=lambda item: (item["name"].lower(), item["path"].lower()))


def _write_report(path: str, payload: dict[str, Any]) -> str:
    if not str(path or "").strip():
        return ""
    target = Path(path).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return str(target)


def _apps_list(args) -> dict[str, Any]:
    apps = _installed_apps()
    payload: dict[str, Any] = {
        "status": "ok",
        "outcome": "succeeded",
        "mode": "list",
        "count": len(apps),
        "apps": apps,
    }
    report_path = _write_report(args.path, payload)
    if report_path:
        payload["report_path"] = report_path
    return payload


def _apps_verify(args) -> dict[str, Any]:
    apps = _installed_apps()
    rows = []
    for app in apps:
        rows.append(
            {
                **app,
                "action": "app.open",
                "status": "ready",
                "outcome": "succeeded",
                "verification": "path-exists-and-router-can-address-app",
            }
        )
    payload: dict[str, Any] = {
        "status": "ok",
        "outcome": "succeeded",
        "mode": "non_launching",
        "count": len(rows),
        "verified": len(rows),
        "blocked": 0,
        "apps": rows,
        "summary": {
            "ready": len(rows),
            "blocked": 0,
            "launches_performed": 0,
        },
    }
    report_path = _write_report(args.path, payload)
    if report_path:
        payload["report_path"] = report_path
    return payload


def _call_desktop_control(tool_dir: Path, command_args: list[str], *, timeout_s: float = 120.0) -> dict[str, Any]:
    entrypoint = _desktop_control_path(tool_dir)
    if not entrypoint.exists():
        return {
            "status": "unsupported",
            "outcome": "blocked",
            "error": f"desktop-control-lite not found at {entrypoint}",
        }
    result = _run([sys.executable, str(entrypoint), *command_args, "--format", "json"], timeout_s=timeout_s)
    payload = _load_json(result.stdout)
    if payload:
        payload["provider_entrypoint"] = str(entrypoint)
        return payload
    return {
        "status": "failed",
        "outcome": "failed",
        "error": (result.stderr or result.stdout or f"desktop-control-lite exited {result.returncode}").strip(),
        "provider_entrypoint": str(entrypoint),
    }


def preflight(tool_dir: Path, args) -> dict[str, Any]:
    desktop_control = _desktop_control_path(tool_dir)
    return {
        "status": "ok",
        "outcome": "succeeded",
        "checks": {
            "desktop_control_lite": "ready" if _safe_exists(desktop_control) else "missing",
            "cliclick": "ready" if shutil.which("cliclick") or _safe_exists("/opt/homebrew/bin/cliclick") else "missing",
            "screencapture": "ready" if _safe_exists("/usr/sbin/screencapture") else "missing",
            "gui_session": "ready" if os.getenv("DISPLAY") or os.getenv("__CF_USER_TEXT_ENCODING") else "unknown",
        },
    }


def _dry_run(action: str, args) -> dict[str, Any]:
    return {
        "status": "dry-run",
        "outcome": "succeeded",
        "planned_action": action,
        "app": getattr(args, "app", ""),
        "url": getattr(args, "url", ""),
        "recipients": list(getattr(args, "to", []) or []),
        "subject": getattr(args, "subject", ""),
        "title": getattr(args, "title", ""),
        "target_path": getattr(args, "path", ""),
    }


def _write_file(args) -> dict[str, Any]:
    target = Path(args.path).expanduser().resolve() if str(args.path or "").strip() else Path.cwd() / "zeroturn-artifacts" / "app-control-router" / "file.txt"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(str(args.body or ""), encoding="utf-8")
    return {"status": "created", "outcome": "succeeded", "target_path": str(target), "exists": target.exists()}


def _open_app(app_name: str) -> dict[str, Any]:
    result = _run(["open", "-a", app_name], timeout_s=15.0)
    if result.returncode == 0:
        return {
            "status": "opened",
            "outcome": "succeeded",
            "app": app_name,
            "method": "open -a",
        }
    return {
        "status": "failed",
        "outcome": "failed",
        "app": app_name,
        "method": "open -a",
        "error": (result.stderr or result.stdout or "open -a failed").strip(),
    }


def _open_url(url: str, app_name: str = "") -> dict[str, Any]:
    command = ["open"]
    method = "open"
    if app_name:
        command.extend(["-a", app_name])
        method = "open -a"
    command.append(url)
    result = _run(command, timeout_s=15.0)
    if result.returncode == 0:
        payload = {
            "status": "opened",
            "outcome": "succeeded",
            "url": url,
            "method": method,
        }
        if app_name:
            payload["app"] = app_name
        return payload
    return {
        "status": "failed",
        "outcome": "failed",
        "url": url,
        "app": app_name,
        "method": method,
        "error": (result.stderr or result.stdout or "open URL failed").strip(),
    }


def run(action: str, args, tool_dir: Path) -> dict[str, Any]:
    if getattr(args, "dry_run", False):
        return _dry_run(action, args)
    if action == "apps.list":
        return _apps_list(args)
    if action == "apps.verify":
        return _apps_verify(args)
    if action == "app.open":
        if not args.app:
            return {"status": "blocked", "outcome": "blocked", "error": "app.open requires --app"}
        return _open_app(args.app)
    if action == "browser.open":
        if not args.url:
            return {"status": "blocked", "outcome": "blocked", "error": "browser.open requires --url"}
        return _open_url(args.url, args.app)
    if action == "email.send":
        recipients = [item.strip() for item in (args.to or []) if item.strip()]
        if not recipients or not args.subject or not args.body:
            return {"status": "blocked", "outcome": "blocked", "error": "email.send requires --to, --subject, and --body"}
        command_args = ["mail-send", "--subject", args.subject, "--body", args.body]
        for recipient in recipients:
            command_args.extend(["--to", recipient])
        return _call_desktop_control(tool_dir, command_args, timeout_s=150.0)
    if action == "notes.create":
        command_args = ["notes-create", "--title", args.title, "--body", args.body]
        if args.path:
            command_args.extend(["--path", args.path])
        return _call_desktop_control(tool_dir, command_args, timeout_s=90.0)
    if action == "spreadsheet.create":
        command_args = ["numbers-create", "--title", args.title, "--body", args.body]
        if args.path:
            command_args.extend(["--path", args.path])
        return _call_desktop_control(tool_dir, command_args, timeout_s=120.0)
    if action == "file.create":
        return _write_file(args)
    if action == "screenshot.capture":
        target = args.path or str(Path.cwd() / "zeroturn-artifacts" / "app-control-router" / "screenshot.png")
        return _call_desktop_control(tool_dir, ["capture", "--path", target], timeout_s=30.0)
    if action == "dialog.click":
        command_args = ["dialog", "--mode", "click"]
        if args.button_label:
            command_args.extend(["--button-label", args.button_label])
        return _call_desktop_control(tool_dir, command_args, timeout_s=30.0)
    return {"status": "unsupported", "outcome": "blocked", "error": f"unsupported action for macOS provider: {action}"}
