from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from typing import Optional

from .bridge import ZeroTurnBridge
from .models import Profile
from .router import bundled_router_path, dispatch_request, payload_succeeded, render_reply


def _print_json(payload: object) -> None:
    print(json.dumps(payload, indent=2, sort_keys=True, default=str))


def _profile_from_args(args: argparse.Namespace) -> Profile:
    return Profile(cwd=args.cwd, add_dirs=tuple(args.add_dir or ()))


def _capabilities() -> dict[str, object]:
    path = bundled_router_path().parent / "capabilities.json"
    return json.loads(path.read_text(encoding="utf-8"))


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="ZeroTurn deterministic fast-path router.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    parse_parser = subparsers.add_parser("parse", help="Parse a request into a direct action without running it.")
    parse_parser.add_argument("text")
    parse_parser.add_argument("--cwd", default=".")
    parse_parser.add_argument("--chat-id", type=int, default=0)
    parse_parser.add_argument("--add-dir", action="append", default=[])

    dispatch_parser = subparsers.add_parser("dispatch", help="Parse and dispatch a request through app-control-router.")
    dispatch_parser.add_argument("text")
    dispatch_parser.add_argument("--cwd", default=".")
    dispatch_parser.add_argument("--chat-id", type=int, default=0)
    dispatch_parser.add_argument("--add-dir", action="append", default=[])
    dispatch_parser.add_argument("--dry-run", action="store_true")
    dispatch_parser.add_argument("--reply", action="store_true", help="Print chat-style reply instead of JSON.")

    subparsers.add_parser("capabilities", help="Print bundled router capabilities.")
    subparsers.add_parser("mcp", help="Run the ZeroTurn MCP stdio server.")

    benchmark_parser = subparsers.add_parser("benchmark", help="Benchmark ZeroTurn fast paths.")
    benchmark_parser.add_argument("--cases", default="")
    benchmark_parser.add_argument("--cwd", default=".")
    benchmark_parser.add_argument("--chat-id", type=int, default=42)
    benchmark_parser.add_argument("--iterations", type=int, default=50)
    benchmark_parser.add_argument("--cli-iterations", type=int, default=10)
    benchmark_parser.add_argument("--include-codex", action="store_true")
    benchmark_parser.add_argument("--codex-iterations", type=int, default=1)
    benchmark_parser.add_argument("--codex-timeout", type=float, default=120.0)
    benchmark_parser.add_argument("--output", default="")

    args = parser.parse_args(argv)

    if args.command == "capabilities":
        _print_json(_capabilities())
        return 0

    if args.command == "mcp":
        from .mcp_server import main as mcp_main

        return mcp_main()

    if args.command == "benchmark":
        from .benchmark import DEFAULT_CASES_PATH, run_benchmark

        if not args.cases:
            args.cases = str(DEFAULT_CASES_PATH)
        results = run_benchmark(args)
        _print_json(results)
        if args.output:
            from pathlib import Path

            output_path = Path(args.output)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(results, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8")
        return 0 if results.get("ok") else 1

    bridge = ZeroTurnBridge(_profile_from_args(args), chat_id=args.chat_id)
    request = bridge.parse(args.text)
    if request is None:
        _print_json({"status": "no_match"})
        return 2

    if args.command == "parse":
        _print_json({"status": "ok", "request": asdict(request)})
        return 0

    payload = dispatch_request(request, dry_run=args.dry_run)
    if args.reply:
        print(render_reply(request, payload))
    else:
        _print_json(payload)
    return 0 if payload_succeeded(payload) else 1


if __name__ == "__main__":
    raise SystemExit(main())
