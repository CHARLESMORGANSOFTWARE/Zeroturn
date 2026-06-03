from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class Profile:
    """Minimal bridge profile used to scope deterministic local actions."""

    name: str = "default"
    cwd: str = "."
    add_dirs: tuple[str, ...] = field(default_factory=tuple)
    codex_home: str = ""
    codex_profile: str = ""
    model: str = ""
    backend: str = ""
    extra_env: tuple[tuple[str, str], ...] = field(default_factory=tuple)
    codex_config: tuple[tuple[str, Any], ...] = field(default_factory=tuple)

    def cache_payload(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class DesktopRequest:
    """A parsed, parameter-complete local action."""

    action: str
    app: str = ""
    url: str = ""
    title: str = ""
    body: str = ""
    output_path: str = ""
    original_text: str = ""

    @property
    def ready(self) -> bool:
        if self.action == "browser-open":
            return bool(self.url)
        if self.action == "file-create":
            return bool(self.output_path)
        if self.action == "activate":
            return bool(self.app)
        return bool(self.action)

