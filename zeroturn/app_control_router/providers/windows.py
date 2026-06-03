from __future__ import annotations

import csv
import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

PROVIDER = "windows"


def _artifact_path(path: str, title: str, extension: str) -> Path:
    if str(path or "").strip():
        target = Path(path).expanduser()
        if target.suffix.lower() != extension.lower():
            target = target.with_suffix(extension)
        return target.resolve()
    safe = "".join(ch if ch.isalnum() or ch in "._-" else "-" for ch in (title or "zeroturn-artifact")).strip("-.") or "zeroturn-artifact"
    if not safe.lower().endswith(extension.lower()):
        safe = f"{safe}{extension}"
    return (Path.cwd() / "zeroturn-artifacts" / "app-control-router" / safe).resolve()


def _write_text(path: Path, title: str, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"# {title}\n\n{body}\n", encoding="utf-8")


def _write_csv(path: Path, title: str, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["Title", title])
        writer.writerow(["Body", body])


def _powershell() -> str:
    return shutil.which("pwsh") or shutil.which("powershell") or "powershell"


def _run_powershell(script: str, *, timeout_s: float = 60.0) -> subprocess.CompletedProcess[str]:
    return subprocess.run([_powershell(), "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script], capture_output=True, text=True, timeout=timeout_s, check=False)


def _open_path(path_or_app: str) -> None:
    os.startfile(path_or_app)  # type: ignore[attr-defined]


def _start_process(target: str) -> dict[str, Any]:
    safe_target = str(target or "").replace("'", "''")
    script = f"Start-Process -FilePath '{safe_target}'"
    result = _run_powershell(script, timeout_s=15.0)
    if result.returncode == 0:
        return {"status": "opened", "outcome": "succeeded", "app": target, "method": "powershell-start-process"}
    try:
        _open_path(target)
        return {"status": "opened", "outcome": "succeeded", "app": target, "method": "os.startfile"}
    except Exception as exc:
        return {
            "status": "failed",
            "outcome": "failed",
            "error": (result.stderr or result.stdout or str(exc) or "open failed").strip(),
            "app": target,
        }


def _capture_screenshot(path: str) -> dict[str, Any]:
    target = Path(path).expanduser().resolve() if str(path or "").strip() else _artifact_path("", "screenshot", ".png")
    target.parent.mkdir(parents=True, exist_ok=True)
    safe_target = str(target).replace("'", "''")
    script = f"""
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$bounds = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
$bitmap = New-Object System.Drawing.Bitmap $bounds.Width, $bounds.Height
$graphics = [System.Drawing.Graphics]::FromImage($bitmap)
$graphics.CopyFromScreen($bounds.Location, [System.Drawing.Point]::Empty, $bounds.Size)
$bitmap.Save('{safe_target}', [System.Drawing.Imaging.ImageFormat]::Png)
$graphics.Dispose()
$bitmap.Dispose()
"""
    result = _run_powershell(script, timeout_s=30.0)
    if result.returncode == 0 and target.exists():
        return {"status": "captured", "outcome": "succeeded", "target_path": str(target), "exists": True, "method": "powershell-system-drawing"}
    return {
        "status": "failed",
        "outcome": "failed",
        "target_path": str(target),
        "exists": target.exists(),
        "error": (result.stderr or result.stdout or "screenshot capture failed").strip(),
    }


def _installed_apps() -> list[dict[str, str]]:
    roots = [
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")),
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")),
        Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
        Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
    ]
    seen: set[str] = set()
    apps: list[dict[str, str]] = []
    for root in roots:
        if not root.exists():
            continue
        for pattern in ("*.lnk", "*.exe"):
            for candidate in root.rglob(pattern):
                resolved = str(candidate.resolve())
                if resolved in seen:
                    continue
                seen.add(resolved)
                apps.append({"name": candidate.stem, "path": resolved, "root": str(root)})
    return sorted(apps, key=lambda item: (item["name"].lower(), item["path"].lower()))


def _write_report(path: str, payload: dict[str, Any]) -> str:
    if not str(path or "").strip():
        return ""
    target = Path(path).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return str(target)


def preflight(tool_dir: Path, args) -> dict[str, Any]:
    return {
        "status": "ok",
        "outcome": "succeeded",
        "checks": {
            "windows": "ready" if os.name == "nt" else "not-current-platform",
            "powershell": "ready" if shutil.which("pwsh") or shutil.which("powershell") else "missing",
            "user_desktop_session": "required",
            "outlook_com": "checked-at-runtime",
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


def _email_send(args) -> dict[str, Any]:
    recipients = [item.strip() for item in (args.to or []) if item.strip()]
    if not recipients or not args.subject or not args.body:
        return {"status": "blocked", "outcome": "blocked", "error": "email.send requires --to, --subject, and --body"}
    quoted_to = ";".join(recipients).replace("'", "''")
    subject = str(args.subject).replace("'", "''")
    body = str(args.body).replace("'", "''")
    script = f"""
try {{
  $outlook = New-Object -ComObject Outlook.Application
  $mail = $outlook.CreateItem(0)
  $mail.To = '{quoted_to}'
  $mail.Subject = '{subject}'
  $mail.Body = '{body}'
  $mail.Send()
  Write-Output 'sent'
  exit 0
}} catch {{
  Write-Error $_.Exception.Message
  exit 1
}}
"""
    result = _run_powershell(script, timeout_s=90.0)
    if result.returncode == 0:
        return {"status": "sent", "outcome": "succeeded", "method": "outlook-com", "recipients": recipients, "subject": args.subject}
    target = _artifact_path(args.path, args.subject or "email-draft", ".eml")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        "To: " + ", ".join(recipients) + "\n"
        f"Subject: {args.subject}\n"
        "Content-Type: text/plain; charset=utf-8\n\n"
        + str(args.body or "")
        + "\n",
        encoding="utf-8",
    )
    return {
        "status": "drafted",
        "outcome": "partial",
        "method": "eml-fallback",
        "target_path": str(target),
        "exists": target.exists(),
        "app_error": (result.stderr or result.stdout or "Outlook COM send failed").strip(),
    }


def run(action: str, args, tool_dir: Path) -> dict[str, Any]:
    if getattr(args, "dry_run", False):
        return _dry_run(action, args)
    if action in {"apps.list", "apps.verify"}:
        apps = _installed_apps()
        rows = [
            {
                **app,
                "action": "app.open",
                "status": "ready",
                "outcome": "succeeded",
                "verification": "path-exists-and-router-can-address-app",
            }
            for app in apps
        ]
        payload: dict[str, Any] = {
            "status": "ok",
            "outcome": "succeeded",
            "mode": "list" if action == "apps.list" else "non_launching",
            "count": len(rows),
            "verified": len(rows),
            "blocked": 0,
            "apps": rows,
        }
        report_path = _write_report(args.path, payload)
        if report_path:
            payload["report_path"] = report_path
        return payload
    if action == "app.open":
        if not args.app:
            return {"status": "blocked", "outcome": "blocked", "error": "app.open requires --app"}
        return _start_process(args.app)
    if action == "browser.open":
        if not args.url:
            return {"status": "blocked", "outcome": "blocked", "error": "browser.open requires --url"}
        try:
            _open_path(args.url)
            return {"status": "opened", "outcome": "succeeded", "url": args.url}
        except Exception as exc:
            return {"status": "failed", "outcome": "failed", "error": str(exc)}
    if action == "email.send":
        return _email_send(args)
    if action == "notes.create":
        target = _artifact_path(args.path, args.title or "note", ".md")
        _write_text(target, args.title or "Note", args.body or "")
        try:
            _open_path(str(target))
        except Exception:
            pass
        return {"status": "created", "outcome": "succeeded", "fallback": "markdown-note", "target_path": str(target), "exists": target.exists()}
    if action == "spreadsheet.create":
        target = _artifact_path(args.path, args.title or "spreadsheet", ".csv")
        _write_csv(target, args.title or "Spreadsheet", args.body or "")
        try:
            _open_path(str(target))
        except Exception:
            pass
        return {"status": "created", "outcome": "succeeded", "fallback": "csv", "target_path": str(target), "exists": target.exists()}
    if action == "file.create":
        target = _artifact_path(args.path, "file", Path(args.path).suffix or ".txt")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(str(args.body or ""), encoding="utf-8")
        return {"status": "created", "outcome": "succeeded", "target_path": str(target), "exists": target.exists()}
    if action == "screenshot.capture":
        return _capture_screenshot(args.path)
    if action == "dialog.click":
        return {"status": "unsupported", "outcome": "blocked", "error": "Windows dialog automation requires a user-session UIA adapter."}
    return {"status": "unsupported", "outcome": "blocked", "error": f"unsupported action for Windows provider: {action}"}
