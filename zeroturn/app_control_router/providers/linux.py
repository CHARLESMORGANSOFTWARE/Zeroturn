from __future__ import annotations

import csv
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any
from urllib.parse import quote

PROVIDER = "linux"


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


def _run(command: list[str], *, timeout_s: float = 30.0) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, capture_output=True, text=True, timeout=timeout_s, check=False)


def _open(target: str) -> dict[str, Any]:
    opener = shutil.which("xdg-open") or shutil.which("gio")
    if not opener:
        return {"status": "blocked", "outcome": "blocked", "error": "No xdg-open/gio opener available."}
    command = [opener, "open", target] if Path(opener).name == "gio" else [opener, target]
    result = _run(command, timeout_s=10.0)
    if result.returncode == 0:
        return {"status": "opened", "outcome": "succeeded", "target": target, "method": Path(opener).name}
    return {"status": "failed", "outcome": "failed", "error": (result.stderr or result.stdout or "open failed").strip(), "target": target}


def _write_text(path: Path, title: str, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"# {title}\n\n{body}\n", encoding="utf-8")


def _write_csv(path: Path, title: str, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["Title", title])
        writer.writerow(["Body", body])


def _installed_apps() -> list[dict[str, str]]:
    roots = [
        Path("/usr/share/applications"),
        Path("/usr/local/share/applications"),
        Path.home() / ".local" / "share" / "applications",
    ]
    seen: set[str] = set()
    apps: list[dict[str, str]] = []
    for root in roots:
        if not root.exists():
            continue
        for candidate in root.glob("*.desktop"):
            resolved = str(candidate.resolve())
            if resolved in seen:
                continue
            seen.add(resolved)
            name = candidate.stem
            try:
                for line in candidate.read_text(encoding="utf-8", errors="ignore").splitlines():
                    if line.startswith("Name="):
                        name = line.split("=", 1)[1].strip() or name
                        break
            except Exception:
                pass
            apps.append({"name": name, "path": resolved, "root": str(root)})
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
            "desktop_session": "ready" if shutil.which("xdg-open") else "limited",
            "xdg_open": "ready" if shutil.which("xdg-open") else "missing",
            "gio": "ready" if shutil.which("gio") else "missing",
            "libreoffice": "ready" if shutil.which("libreoffice") or shutil.which("soffice") else "missing",
            "screenshot": next((name for name in ("gnome-screenshot", "spectacle", "scrot", "import") if shutil.which(name)), "missing"),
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
                "verification": "desktop-file-exists-and-router-can-address-app",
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
        app_path = shutil.which(args.app)
        if app_path:
            subprocess.Popen([app_path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return {"status": "opened", "outcome": "succeeded", "app": args.app, "target": app_path}
        return _open(args.app)
    if action == "browser.open":
        if not args.url:
            return {"status": "blocked", "outcome": "blocked", "error": "browser.open requires --url"}
        return _open(args.url)
    if action == "email.send":
        recipients = [item.strip() for item in (args.to or []) if item.strip()]
        if not recipients or not args.subject or not args.body:
            return {"status": "blocked", "outcome": "blocked", "error": "email.send requires --to, --subject, and --body"}
        mailto = "mailto:" + quote(",".join(recipients), safe="@,._+-") + "?subject=" + quote(args.subject) + "&body=" + quote(args.body)
        opened = _open(mailto)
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
            "method": "mailto-and-eml-fallback",
            "open_status": opened.get("status"),
            "target_path": str(target),
            "exists": target.exists(),
        }
    if action == "notes.create":
        target = _artifact_path(args.path, args.title or "note", ".md")
        _write_text(target, args.title or "Note", args.body or "")
        opened = _open(str(target))
        return {"status": "created", "outcome": "succeeded", "fallback": "markdown-note", "target_path": str(target), "exists": target.exists(), "open_status": opened.get("status")}
    if action == "spreadsheet.create":
        target = _artifact_path(args.path, args.title or "spreadsheet", ".csv")
        _write_csv(target, args.title or "Spreadsheet", args.body or "")
        opener = shutil.which("libreoffice") or shutil.which("soffice")
        if opener:
            subprocess.Popen([opener, str(target)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            open_status = "opened"
        else:
            open_status = _open(str(target)).get("status")
        return {"status": "created", "outcome": "succeeded", "fallback": "csv", "target_path": str(target), "exists": target.exists(), "open_status": open_status}
    if action == "file.create":
        target = Path(args.path).expanduser().resolve() if args.path else _artifact_path("", "file", ".txt")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(str(args.body or ""), encoding="utf-8")
        return {"status": "created", "outcome": "succeeded", "target_path": str(target), "exists": target.exists()}
    if action == "screenshot.capture":
        target = Path(args.path).expanduser().resolve() if args.path else _artifact_path("", "screenshot", ".png")
        target.parent.mkdir(parents=True, exist_ok=True)
        for command in (["gnome-screenshot", "-f", str(target)], ["spectacle", "-b", "-o", str(target)], ["scrot", str(target)], ["import", "-window", "root", str(target)]):
            if shutil.which(command[0]):
                result = _run(command, timeout_s=30.0)
                if result.returncode == 0 and target.exists():
                    return {"status": "captured", "outcome": "succeeded", "target_path": str(target), "method": command[0], "exists": True}
        return {"status": "blocked", "outcome": "blocked", "error": "No supported screenshot tool is available."}
    if action == "dialog.click":
        return {"status": "unsupported", "outcome": "blocked", "error": "Linux dialog automation requires an AT-SPI adapter for the target desktop."}
    return {"status": "unsupported", "outcome": "blocked", "error": f"unsupported action for Linux provider: {action}"}
