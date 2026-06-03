from __future__ import annotations

from typing import Any, Iterable, Mapping, Optional

from .cache import CapabilityCache
from .intents import parse_local_app_request
from .models import DesktopRequest, Profile
from .router import dispatch_request, render_reply


class ZeroTurnBridge:
    """Small bridge facade for deterministic fast paths."""

    def __init__(self, profile: Optional[Profile] = None, *, chat_id: int = 0, cache_ttl_s: float = 45.0) -> None:
        self.profile = profile or Profile()
        self.chat_id = chat_id
        self.capabilities = CapabilityCache(cache_ttl_s)

    def parse(self, text: str) -> Optional[DesktopRequest]:
        return parse_local_app_request(text, self.profile, self.chat_id)

    def dispatch(self, request: DesktopRequest, *, dry_run: bool = False) -> Mapping[str, object]:
        return dispatch_request(request, dry_run=dry_run)

    def handle(self, text: str, *, dry_run: bool = False) -> str:
        request = self.parse(text)
        if request is None:
            return ""
        payload = self.dispatch(request, dry_run=dry_run)
        return render_reply(request, payload)

    def inspect_capabilities(self, inspector: Any, sections: Iterable[str], *, force_refresh: bool = False) -> Any:
        return self.capabilities.inspect(inspector, self.profile, sections, force_refresh=force_refresh)
