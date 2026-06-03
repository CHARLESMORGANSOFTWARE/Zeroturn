from __future__ import annotations

import os
import re
from typing import Optional
from urllib.parse import urlparse

from .models import DesktopRequest, Profile

LOCAL_BROWSER_APP_ALIASES = {
    "chrome": "Google Chrome",
    "firefox": "Firefox",
    "google chrome": "Google Chrome",
    "microsoft edge": "Microsoft Edge",
    "safari": "Safari",
}
LOCAL_TEXT_FILE_EXTENSIONS = {".csv", ".html", ".json", ".md", ".tsv", ".txt", ".yaml", ".yml"}
LOCAL_APP_OPEN_URL_PATTERN = re.compile(r"\b(?P<url>(?:https?|file)://[^\s<>'\"]+)", re.IGNORECASE)
LOCAL_FILE_CREATE_EXTENSION_PATTERN = r"(?:csv|html|json|md|tsv|txt|ya?ml)"


def normalize_text(text: object) -> str:
    return " ".join(str(text or "").strip().lower().split())


def safe_name(value: str) -> str:
    basename = os.path.basename(str(value or "").strip()) or "artifact"
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", basename).strip(".-")
    return cleaned or "artifact"


def workspace_roots(profile: Profile) -> tuple[str, ...]:
    roots = [os.path.abspath(str(profile.cwd or ".").strip() or ".")]
    roots.extend(os.path.abspath(os.path.expanduser(path)) for path in profile.add_dirs if str(path or "").strip())
    return tuple(dict.fromkeys(roots))


def _clean_url_for_open(value: str) -> str:
    cleaned = str(value or "").strip()
    while cleaned and cleaned[-1] in ".,!?;":
        cleaned = cleaned[:-1]
    return cleaned


def _extract_browser_app(text: str) -> str:
    normalized = normalize_text(text).strip(" .!?")
    for alias, app in sorted(LOCAL_BROWSER_APP_ALIASES.items(), key=lambda item: (-len(item[0]), item[0])):
        if re.search(rf"\b(?:in|with|using|via|on)\s+{re.escape(alias)}\b", normalized):
            return app
    return ""


def parse_browser_open_request(text: str) -> Optional[DesktopRequest]:
    raw = str(text or "").strip()
    normalized = normalize_text(raw).strip(" .!?")
    if not normalized or not re.search(r"\b(?:open|launch|visit|browse|go to|navigate to)\b", normalized):
        return None

    match = LOCAL_APP_OPEN_URL_PATTERN.search(raw)
    if not match:
        return None
    url = _clean_url_for_open(match.group("url"))
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https", "file"}:
        return None
    if parsed.scheme in {"http", "https"} and not parsed.netloc:
        return None
    return DesktopRequest(action="browser-open", app=_extract_browser_app(raw), url=url, original_text=raw)


def _clean_file_create_path(value: str) -> str:
    cleaned = str(value or "").strip().strip("\"'")
    while cleaned and cleaned[-1] in ".,!?;":
        cleaned = cleaned[:-1]
    return cleaned


def _clean_file_create_body(value: str) -> str:
    cleaned = str(value or "").strip()
    if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in {"'", '"'}:
        cleaned = cleaned[1:-1]
    return cleaned


def extract_file_create_target(text: str) -> str:
    raw = str(text or "").strip()
    if not raw:
        return ""

    quoted_label_pattern = (
        rf"\b(?:path|called|named|as|at|to|file(?:\s+(?:called|named|at|to|as))?)\s+"
        rf"(?P<quote>[\"'])(?P<path>.+?\.{LOCAL_FILE_CREATE_EXTENSION_PATTERN})(?P=quote)"
    )
    match = re.search(quoted_label_pattern, raw, flags=re.IGNORECASE)
    if match:
        return _clean_file_create_path(match.group("path"))

    unquoted_label_pattern = (
        rf"\b(?:path|called|named|as|at|to|file(?:\s+(?:called|named|at|to|as))?)\s+"
        rf"(?P<path>[^\s\"'<>|]+\.{LOCAL_FILE_CREATE_EXTENSION_PATTERN})\b"
    )
    match = re.search(unquoted_label_pattern, raw, flags=re.IGNORECASE)
    if match:
        return _clean_file_create_path(match.group("path"))

    match = re.search(rf"(?P<path>(?:~|/|\./|\.\./)?[A-Za-z0-9_./~-]+\.{LOCAL_FILE_CREATE_EXTENSION_PATTERN})\b", raw, flags=re.IGNORECASE)
    if match:
        return _clean_file_create_path(match.group("path"))
    return ""


def resolve_file_create_path(profile: Profile, chat_id: int, requested_path: str) -> str:
    raw_path = _clean_file_create_path(requested_path)
    if not raw_path:
        return ""
    extension = os.path.splitext(raw_path)[1].lower()
    if extension not in LOCAL_TEXT_FILE_EXTENSIONS:
        return ""

    if os.path.basename(raw_path) == raw_path:
        candidate = os.path.join(profile.cwd, "zeroturn-artifacts", str(chat_id), "app-control", safe_name(raw_path))
    elif raw_path.startswith("~"):
        candidate = os.path.abspath(os.path.expanduser(raw_path))
    elif os.path.isabs(raw_path):
        candidate = os.path.abspath(raw_path)
    else:
        candidate = os.path.abspath(os.path.join(profile.cwd, raw_path))

    real_candidate = os.path.realpath(candidate)
    for root in workspace_roots(profile):
        real_root = os.path.realpath(root)
        try:
            if os.path.commonpath([real_root, real_candidate]) == real_root:
                return candidate
        except ValueError:
            continue
    return ""


def extract_file_create_body(text: str) -> tuple[bool, str]:
    raw = str(text or "").strip()
    normalized = normalize_text(raw).strip(" .!?")
    if re.search(r"\b(?:empty|blank)\s+(?:file|document|artifact)\b|\b(?:file|document|artifact)\s+(?:empty|blank)\b", normalized):
        return True, ""

    patterns = (
        r"\bwith\s+(?:body|content|contents|text)\s+(?P<body>.+?)\s*$",
        r"\b(?:containing|that says|saying)\s+(?P<body>.+?)\s*$",
        r"\b(?:body|content|contents)\s*[:.-]\s*(?P<body>.+?)\s*$",
    )
    for pattern in patterns:
        match = re.search(pattern, raw, flags=re.IGNORECASE | re.DOTALL)
        if match:
            return True, _clean_file_create_body(match.group("body"))
    return False, ""


def parse_file_create_request(text: str, profile: Profile, chat_id: int, target_path: str = "") -> Optional[DesktopRequest]:
    raw = str(text or "").strip()
    normalized = normalize_text(raw).strip(" .!?")
    if not normalized or not re.search(r"\b(?:create|make|new|write|save|export)\b", normalized):
        return None
    target = target_path or extract_file_create_target(raw)
    if not target:
        return None
    has_body, body = extract_file_create_body(raw)
    if not has_body:
        return None
    output_path = resolve_file_create_path(profile, chat_id, target)
    if not output_path:
        return None
    return DesktopRequest(
        action="file-create",
        title=os.path.basename(output_path),
        body=body,
        output_path=output_path,
        original_text=raw,
    )


def parse_local_app_request(text: str, profile: Profile, chat_id: int = 0) -> Optional[DesktopRequest]:
    raw = str(text or "").strip()
    normalized = normalize_text(raw).strip(" .!?")
    if not normalized:
        return None

    browser_request = parse_browser_open_request(raw)
    if browser_request is not None:
        return browser_request

    file_target = extract_file_create_target(raw)
    file_request = parse_file_create_request(raw, profile, chat_id, file_target)
    if file_request is not None:
        return file_request
    return None

