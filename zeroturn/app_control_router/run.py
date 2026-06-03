#!/usr/bin/env python3
from __future__ import annotations

import argparse
import importlib
import json
import platform
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Mapping, Optional

TOOL_NAME = "app-control-router"
DISPLAY_NAME = "App Control Router"
DESCRIPTION = "Cross-platform app-control router with macOS, Windows, and Linux providers for ZeroTurn local actions"
TOOL_DIR = Path(__file__).resolve().parent
CAPABILITIES_PATH = TOOL_DIR / "capabilities.json"
SUCCESS_STATUSES = {
    "ok",
    "ready",
    "opened",
    "sent",
    "queued",
    "drafted",
    "created",
    "captured",
    "clicked",
    "dry-run",
}
FAILURE_STATUSES = {"failed", "blocked", "unsupported", "no_match"}
AIRGAP_PASS_STATUSES = {
    "ok",
    "ready",
    "opened",
    "sent",
    "queued",
    "drafted",
    "created",
    "captured",
    "clicked",
    "dry-run",
}


def _load_capability_catalog() -> Mapping[str, Any]:
    try:
        payload = json.loads(CAPABILITIES_PATH.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"status": "failed", "error": f"failed to load capabilities.json: {exc}"}
    return payload if isinstance(payload, Mapping) else {"status": "failed", "error": "capabilities.json must be an object"}


def _provider_name(requested: str) -> str:
    raw = str(requested or "auto").strip().lower()
    if raw != "auto":
        return raw
    system = platform.system().lower()
    if system == "darwin":
        return "macos"
    if system == "windows":
        return "windows"
    if system == "linux":
        return "linux"
    return "unsupported"


def _load_provider(name: str):
    if name not in {"macos", "windows", "linux"}:
        return None
    if __package__:
        return importlib.import_module(f"{__package__}.providers.{name}")
    return importlib.import_module(f"providers.{name}")


def _base_payload(action: str, provider_name: str) -> dict[str, Any]:
    return {
        "tool": TOOL_NAME,
        "display_name": DISPLAY_NAME,
        "description": DESCRIPTION,
        "action": action,
        "provider": provider_name,
        "platform": platform.system().lower() or "unknown",
    }


def _path_exists(value: object) -> bool:
    raw = str(value or "").strip()
    if not raw:
        return False
    try:
        return Path(raw).expanduser().exists()
    except Exception:
        return False


def _confirmation(
    *,
    status: str,
    verified: bool,
    method: str,
    evidence: list[str],
    confidence: str = "medium",
    note: str = "",
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "status": status,
        "verified": verified,
        "method": method,
        "confidence": confidence,
        "evidence": evidence,
    }
    if note:
        payload["note"] = note
    return payload


def _confirmation_for_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    action = str(payload.get("action", "") or "").strip()
    status = str(payload.get("status", "") or "").strip().lower()
    outcome = str(payload.get("outcome", "") or "").strip().lower()
    evidence: list[str] = []

    if status == "dry-run":
        planned = str(payload.get("planned_action") or action or "action").strip()
        return _confirmation(
            status="dry-run",
            verified=True,
            method="argument validation",
            confidence="high",
            evidence=[f"Validated dry-run plan for {planned}; no side effect was attempted."],
        )

    if status in {"failed", "blocked", "unsupported", "no_match"} or outcome in {"failed", "blocked"}:
        error = str(payload.get("error") or "").strip()
        if error:
            evidence.append(error)
        return _confirmation(
            status="failed",
            verified=False,
            method="provider result",
            confidence="high",
            evidence=evidence or [f"Provider returned {status or outcome or 'failure'}."],
        )

    if action == "email.send":
        mail_state = payload.get("mail_state")
        if isinstance(mail_state, Mapping):
            sent_count = int(mail_state.get("sent") or 0)
            outgoing_count = int(mail_state.get("outgoing") or 0)
            draft_count = int(mail_state.get("drafts") or 0)
            source = str(mail_state.get("source") or "mail-state").strip()
            if sent_count > 0:
                return _confirmation(
                    status="verified",
                    verified=True,
                    method=f"{source} subject search",
                    confidence="high",
                    evidence=[f"Sent mailbox contains {sent_count} message(s) with the requested subject."],
                )
            if outgoing_count > 0:
                return _confirmation(
                    status="partial",
                    verified=False,
                    method=f"{source} subject search",
                    confidence="medium",
                    evidence=[f"Outbox contains {outgoing_count} message(s) with the requested subject."],
                    note="The send was accepted locally but final delivery was not confirmed before timeout.",
                )
            if draft_count > 0:
                return _confirmation(
                    status="partial",
                    verified=False,
                    method=f"{source} subject search",
                    confidence="medium",
                    evidence=[f"Drafts contains {draft_count} message(s) with the requested subject."],
                    note="A draft exists, but the send action was not confirmed.",
                )
        target_path = str(payload.get("target_path") or "").strip()
        if target_path and _path_exists(target_path):
            return _confirmation(
                status="partial",
                verified=False,
                method="fallback artifact existence",
                confidence="high",
                evidence=[f"Fallback email artifact exists at {target_path}."],
                note="This confirms a local draft artifact, not delivery.",
            )
        if status in {"sent", "queued"}:
            return _confirmation(
                status="accepted",
                verified=False,
                method=str(payload.get("method") or "provider result"),
                confidence="medium",
                evidence=[f"Provider returned status {status}; no post-send mailbox evidence was available."],
            )

    if action in {"apps.list", "apps.verify"}:
        count = int(payload.get("count") or 0)
        verified_count = int(payload.get("verified") or count)
        blocked = int(payload.get("blocked") or 0)
        return _confirmation(
            status="verified" if blocked == 0 else "partial",
            verified=blocked == 0,
            method="installed-app inventory",
            confidence="high",
            evidence=[f"{verified_count}/{count} installed app route(s) verified; blocked={blocked}."],
        )

    if action == "airgap.verify":
        airgap_ready = bool(payload.get("airgap_ready"))
        workflow_checks = payload.get("workflow_checks")
        check_count = len(workflow_checks) if isinstance(workflow_checks, list) else 0
        failed = [item for item in workflow_checks or [] if isinstance(item, Mapping) and not item.get("passed")] if isinstance(workflow_checks, list) else []
        return _confirmation(
            status="verified" if airgap_ready else "partial",
            verified=airgap_ready,
            method="airgap workflow checks",
            confidence="high",
            evidence=[f"{check_count - len(failed)}/{check_count} workflow check(s) passed."],
        )

    target_path = str(payload.get("target_path") or payload.get("report_path") or "").strip()
    exists_value = payload.get("exists")
    if action in {"file.create", "notes.create", "spreadsheet.create", "screenshot.capture"} or target_path:
        if bool(exists_value) or _path_exists(target_path):
            label = "Screenshot" if action == "screenshot.capture" else "Artifact"
            return _confirmation(
                status="verified",
                verified=True,
                method="filesystem existence check",
                confidence="high",
                evidence=[f"{label} exists at {target_path}." if target_path else f"{label} exists."],
            )
        if status in {"created", "captured"}:
            return _confirmation(
                status="accepted",
                verified=False,
                method="provider result",
                confidence="medium",
                evidence=[f"Provider returned {status}, but no target path could be verified."],
            )

    if action in {"app.open", "browser.open"} or status == "opened":
        target = str(payload.get("app") or payload.get("url") or payload.get("target") or "").strip()
        method = str(payload.get("method") or "OS open command").strip()
        return _confirmation(
            status="accepted",
            verified=True,
            method=method,
            confidence="medium",
            evidence=[f"The OS accepted the open request{f' for {target}' if target else ''}."],
            note="This confirms launch handoff, not that every UI element in the app is ready.",
        )

    if action == "dialog.click" or status == "clicked":
        selected = str(payload.get("selected_button") or payload.get("button_label") or "").strip()
        return _confirmation(
            status="verified",
            verified=True,
            method="provider click result",
            confidence="medium",
            evidence=[f"Provider clicked {selected!r}." if selected else "Provider returned clicked."],
        )

    if status in SUCCESS_STATUSES or outcome == "succeeded":
        return _confirmation(
            status="accepted",
            verified=True,
            method="provider result",
            confidence="medium",
            evidence=[f"Provider returned status {status or 'ok'}."],
        )

    return _confirmation(
        status="unverified",
        verified=False,
        method="provider result",
        confidence="low",
        evidence=["No verification evidence was available."],
    )


def _attach_confirmation(payload: dict[str, Any]) -> None:
    existing = payload.get("confirmation")
    if isinstance(existing, Mapping):
        return
    payload["confirmation"] = _confirmation_for_payload(payload)


def _write_report_if_requested(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    if args.action not in {"airgap.verify", "apps.list", "apps.verify"} or not str(args.path or "").strip():
        return
    target = Path(args.path).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    payload["report_path"] = str(target)
    target.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _clone_args(args: argparse.Namespace, **updates: Any) -> argparse.Namespace:
    values = vars(args).copy()
    values.update(updates)
    return argparse.Namespace(**values)


def _airgap_work_dir(args: argparse.Namespace) -> Path:
    if str(args.path or "").strip():
        report_path = Path(args.path).expanduser().resolve()
        return report_path.parent / report_path.stem
    return (Path.cwd() / "zeroturn-artifacts" / "app-control-router" / f"airgap-{time.strftime('%Y%m%d-%H%M%S')}").resolve()


def _payload_passed(payload: Mapping[str, Any]) -> bool:
    status = str(payload.get("status", "") or "").strip().lower()
    return status in AIRGAP_PASS_STATUSES


def _workflow_check(name: str, action: str, payload: Mapping[str, Any], *, required: bool = True) -> dict[str, Any]:
    passed = _payload_passed(payload)
    return {
        "name": name,
        "action": action,
        "required": required,
        "passed": passed,
        "status": payload.get("status", ""),
        "outcome": payload.get("outcome", ""),
        "fallback": payload.get("fallback", ""),
        "target_path": payload.get("target_path", ""),
        "error": payload.get("error", ""),
        "payload": dict(payload),
    }


def _provider_action(provider: Any, action: str, args: argparse.Namespace, tool_dir: Path, **updates: Any) -> dict[str, Any]:
    action_args = _clone_args(args, action=action, **updates)
    payload = provider.run(action, action_args, tool_dir)
    return dict(payload) if isinstance(payload, Mapping) else {"status": "failed", "error": f"{action} returned a non-object payload"}


def _default_open_app(provider_name: str) -> str:
    if provider_name == "macos":
        return "Calculator"
    if provider_name == "windows":
        return "notepad"
    if provider_name == "linux":
        for candidate in ("x-terminal-emulator", "kgx", "gnome-terminal", "konsole", "xterm", "gedit", "kate", "mousepad", "firefox"):
            if shutil.which(candidate):
                return candidate
    return ""


def _spreadsheet_smoke_path(provider_name: str, work_dir: Path) -> Path:
    if provider_name == "macos":
        return work_dir / "spreadsheet.numbers"
    return work_dir / "spreadsheet.csv"


def _provider_recipe(provider_name: str, open_app: str, work_dir: Path) -> dict[str, Any]:
    recipes = {
        "macos": {
            "desktop_primitives": ["open", "osascript", "System Events", "screencapture", "cliclick when installed"],
            "safe_open_target": open_app,
            "native_workflows": ["Mail dry-run contract", "Notes AppleScript", "Numbers AppleScript", "screenshot capture"],
            "artifact_fallbacks": ["Markdown note", "CSV spreadsheet", "local files"],
            "permission_gates": ["Accessibility", "Automation", "Screen Recording", "Mail/Contacts when sending real email"],
        },
        "windows": {
            "desktop_primitives": ["PowerShell", "Start-Process/os.startfile", "Outlook COM when available", ".NET screenshot capture"],
            "safe_open_target": open_app,
            "native_workflows": ["Outlook dry-run contract", "local file artifacts", "screenshot capture"],
            "artifact_fallbacks": ["EML draft", "Markdown note", "CSV spreadsheet", "local files"],
            "permission_gates": ["interactive user desktop session", "not Windows Session 0", "Outlook profile for real email", "UIA adapter for deep dialogs"],
        },
        "linux": {
            "desktop_primitives": ["xdg-open/gio", "desktop files", "LibreOffice/soffice when available", "screenshot tools"],
            "safe_open_target": open_app or "first available terminal/editor/browser candidate",
            "native_workflows": ["XDG app launch", "local file artifacts", "LibreOffice CSV open when available"],
            "artifact_fallbacks": ["EML draft", "Markdown note", "CSV spreadsheet", "local files"],
            "permission_gates": ["active X11 or Wayland desktop session", "portal/screenshot permissions", "AT-SPI adapter for deep dialogs"],
        },
    }
    recipe = dict(recipes.get(provider_name, {}))
    recipe["work_dir"] = str(work_dir)
    return recipe


def _run_airgap_verify(provider: Any, provider_name: str, args: argparse.Namespace, tool_dir: Path) -> dict[str, Any]:
    work_dir = _airgap_work_dir(args)
    work_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    body = f"ZeroTurn local app-control airgap readiness check {stamp}."

    preflight = dict(provider.preflight(tool_dir, args))
    inventory = _provider_action(provider, "apps.verify", args, tool_dir, path="", dry_run=False)

    browser_target = work_dir / "browser-open.html"
    browser_target.write_text(
        "<!doctype html><meta charset=\"utf-8\"><title>ZeroTurn Airgap App-Control Check</title>"
        f"<body><h1>ZeroTurn Airgap App-Control Check</h1><p>{body}</p></body>\n",
        encoding="utf-8",
    )

    workflow_args = {"dry_run": bool(args.dry_run)}
    open_app = _default_open_app(provider_name)
    open_app_payload = (
        _provider_action(provider, "app.open", args, tool_dir, app=open_app, **workflow_args)
        if open_app
        else {"status": "unsupported", "outcome": "blocked", "error": "No safe default app-open smoke target is available in this desktop session."}
    )
    checks = [
        _workflow_check(
            "app.open.safe-default",
            "app.open",
            open_app_payload,
        ),
        _workflow_check(
            "browser.open.local-file",
            "browser.open",
            _provider_action(provider, "browser.open", args, tool_dir, url=browser_target.as_uri(), **workflow_args),
        ),
        _workflow_check(
            "file.create",
            "file.create",
            _provider_action(provider, "file.create", args, tool_dir, path=str(work_dir / "file-create.txt"), body=body, **workflow_args),
        ),
        _workflow_check(
            "screenshot.capture",
            "screenshot.capture",
            _provider_action(provider, "screenshot.capture", args, tool_dir, path=str(work_dir / "screenshot.png"), **workflow_args),
        ),
        _workflow_check(
            "notes.create",
            "notes.create",
            _provider_action(provider, "notes.create", args, tool_dir, title="ZeroTurn Airgap App-Control Check", body=body, path=str(work_dir / "note.md"), **workflow_args),
        ),
        _workflow_check(
            "spreadsheet.create",
            "spreadsheet.create",
            _provider_action(
                provider,
                "spreadsheet.create",
                args,
                tool_dir,
                title="ZeroTurn Airgap App-Control Check",
                body=body,
                path=str(_spreadsheet_smoke_path(provider_name, work_dir)),
                **workflow_args,
            ),
        ),
        _workflow_check(
            "email.send.dry-run",
            "email.send",
            _provider_action(
                provider,
                "email.send",
                args,
                tool_dir,
                to=["airgap-check@example.invalid"],
                subject="ZeroTurn Airgap App-Control Check",
                body=body,
                dry_run=True,
            ),
        ),
    ]

    inventory_passed = (
        _payload_passed(inventory)
        and int(inventory.get("count") or 0) > 0
        and int(inventory.get("verified") or 0) == int(inventory.get("count") or 0)
        and int(inventory.get("blocked") or 0) == 0
    )
    required_failures = [check for check in checks if check["required"] and not check["passed"]]
    fallback_checks = [check for check in checks if check.get("fallback")]
    airgap_ready = _payload_passed(preflight) and inventory_passed and not required_failures
    native_app_control_ready = airgap_ready and not fallback_checks

    return {
        "status": "ok" if airgap_ready else "failed",
        "outcome": "succeeded" if airgap_ready else "failed",
        "mode": "dry_run" if args.dry_run else "workflow_smoke",
        "airgap_ready": airgap_ready,
        "native_app_control_ready": native_app_control_ready,
        "work_dir": str(work_dir),
        "provider_recipe": _provider_recipe(provider_name, open_app, work_dir),
        "preflight": preflight,
        "app_inventory": {
            "status": inventory.get("status", ""),
            "mode": inventory.get("mode", ""),
            "count": inventory.get("count", 0),
            "verified": inventory.get("verified", inventory.get("count", 0)),
            "blocked": inventory.get("blocked", 0),
        },
        "count": inventory.get("count", 0),
        "verified": inventory.get("verified", inventory.get("count", 0)),
        "blocked": inventory.get("blocked", 0),
        "workflow_checks": checks,
        "required_failures": required_failures,
        "fallback_checks": fallback_checks,
        "llm_instruction_sources": [
            {
                "surface": "bridge prompt envelope",
                "marker": "[local-app-control-task]",
                "file": "zeroturn/bridge.py",
                "function": "ZeroTurnBridge.handle",
            },
            {
                "surface": "offline capability map",
                "file": "docs/FAST_PATHS.md",
                "function": "fast-path docs",
            },
            {
                "surface": "deterministic router catalog",
                "file": "tools/app-control-router/capabilities.json",
                "actions": ["app.open", "browser.open", "email.send", "notes.create", "spreadsheet.create", "file.create", "screenshot.capture"],
            },
        ],
    }


def build_payload(args: argparse.Namespace) -> dict[str, Any]:
    provider_name = _provider_name(args.provider)
    payload = _base_payload(args.action, provider_name)
    catalog = _load_capability_catalog()
    if args.action == "capabilities":
        payload["status"] = "ok"
        payload["capabilities"] = catalog.get("capabilities", catalog)
        payload["providers"] = catalog.get("providers", {})
        return payload

    provider = _load_provider(provider_name)
    if provider is None:
        payload.update(
            {
                "status": "unsupported",
                "outcome": "blocked",
                "error": f"unsupported app-control provider: {provider_name}",
            }
        )
        return payload

    if args.action == "airgap.verify":
        provider_payload = _run_airgap_verify(provider, provider_name, args, TOOL_DIR)
    elif args.action == "preflight":
        provider_payload = provider.preflight(TOOL_DIR, args)
    else:
        provider_payload = provider.run(args.action, args, TOOL_DIR)
    payload.update(provider_payload)
    payload.setdefault("status", "ok")
    _attach_confirmation(payload)
    _write_report_if_requested(args, payload)
    return payload


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=DESCRIPTION)
    parser.add_argument(
        "action",
        choices=(
            "capabilities",
            "airgap.verify",
            "preflight",
            "apps.list",
            "apps.verify",
            "app.open",
            "browser.open",
            "email.send",
            "notes.create",
            "spreadsheet.create",
            "file.create",
            "screenshot.capture",
            "dialog.click",
        ),
    )
    parser.add_argument("--provider", default="auto", choices=("auto", "macos", "windows", "linux"), help="Provider to use; auto selects from the host OS.")
    parser.add_argument("--app", default="", help="Application name or executable for app.open/browser.open.")
    parser.add_argument("--url", default="", help="URL for browser.open or mailto-style actions.")
    parser.add_argument("--to", action="append", default=[], help="Recipient email address for email.send. Repeat for multiple recipients.")
    parser.add_argument("--subject", default="", help="Subject for email.send.")
    parser.add_argument("--body", default="", help="Body/content for email.send, notes.create, spreadsheet.create, or file.create.")
    parser.add_argument("--title", default="", help="Title/name for notes and spreadsheet artifacts.")
    parser.add_argument("--path", default="", help="Target path for file/artifact/screenshot actions.")
    parser.add_argument("--button-label", default="", help="Preferred button label for dialog.click.")
    parser.add_argument("--dry-run", action="store_true", help="Validate and render the action plan without side effects.")
    parser.add_argument("--format", choices=("json", "text"), default="json")
    args = parser.parse_args(argv)

    payload = build_payload(args)
    status = str(payload.get("status", "") or "").strip().lower()
    if args.format == "text":
        if status in FAILURE_STATUSES:
            print(f"{DISPLAY_NAME}: {payload.get('error', 'failed')}", file=sys.stderr)
            return 1
        print(json.dumps(payload, indent=2, sort_keys=True))
        return 0 if status in SUCCESS_STATUSES else 1

    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0 if status in SUCCESS_STATUSES else 1


if __name__ == "__main__":
    raise SystemExit(main())
