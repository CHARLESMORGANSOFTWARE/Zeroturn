#!/usr/bin/env python3
"""Compatibility wrapper for the packaged ZeroTurn app-control router."""

from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from zeroturn.app_control_router.run import main

if __name__ == "__main__":
    raise SystemExit(main())
