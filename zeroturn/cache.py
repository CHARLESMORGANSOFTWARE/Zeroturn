from __future__ import annotations

import json
import os
import threading
import time
from typing import Any, Dict, Iterable, Optional, Tuple

try:
    DEFAULT_CAPABILITY_CACHE_TTL_S = max(0.0, float(os.getenv("ZEROTURN_CAPABILITY_CACHE_TTL", "45") or "45"))
except Exception:
    DEFAULT_CAPABILITY_CACHE_TTL_S = 45.0


class CapabilityCache:
    """Short-lived in-process cache for expensive capability inspection."""

    def __init__(self, ttl_s: Optional[float] = None, *, ttl_seconds: Optional[float] = None) -> None:
        ttl = DEFAULT_CAPABILITY_CACHE_TTL_S if ttl_s is None and ttl_seconds is None else ttl_s if ttl_s is not None else ttl_seconds
        self.ttl_s = max(0.0, float(ttl))
        self._lock = threading.Lock()
        self._items: Dict[Tuple[str, Tuple[str, ...]], Tuple[float, Any]] = {}

    def clear(self) -> None:
        with self._lock:
            self._items.clear()

    def key(self, subject: Any, sections: Iterable[str]) -> Tuple[str, Tuple[str, ...]]:
        try:
            if hasattr(subject, "cache_payload"):
                payload = subject.cache_payload()
            else:
                payload = {
                    "cwd": os.path.abspath(str(getattr(subject, "cwd", "") or ".").strip() or "."),
                    "workspace_roots": tuple(getattr(subject, "workspace_roots", ()) or ()),
                    "metadata": getattr(subject, "metadata", {}),
                }
            context_key = json.dumps(
                payload,
                sort_keys=True,
                default=str,
            )
        except Exception:
            context_key = repr(subject)
        section_key = tuple(sorted(str(section).strip().lower() for section in sections if str(section).strip()))
        return context_key, section_key

    def inspect(
        self,
        inspector: Any,
        subject: Any,
        sections: Iterable[str],
        *,
        force_refresh: bool = False,
    ) -> Any:
        section_tuple = tuple(str(section).strip().lower() for section in sections if str(section).strip())
        key = self.key(subject, section_tuple)
        now = time.monotonic()
        if not force_refresh and self.ttl_s > 0:
            with self._lock:
                cached = self._items.get(key)
                if cached is not None:
                    cached_at, snapshot = cached
                    if now - cached_at <= self.ttl_s:
                        return snapshot

        if hasattr(inspector, "inspect"):
            snapshot = inspector.inspect(subject, sections=section_tuple)
        else:
            snapshot = inspector(subject, section_tuple)
        if self.ttl_s > 0:
            with self._lock:
                self._items[key] = (now, snapshot)
        return snapshot
