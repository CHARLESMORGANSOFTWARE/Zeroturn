from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Optional

from .bridge import ZeroTurnBridge
from .models import Profile
from .router import dispatch_request, payload_succeeded


DEFAULT_CASES_PATH = Path(__file__).resolve().parent / "benchmark_cases.json"


@dataclass(frozen=True)
class BenchmarkCase:
    id: str
    text: str
    expected_action: str
    expected_handled: bool


def _load_cases(path: Path) -> list[BenchmarkCase]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        raise ValueError("benchmark cases must be a JSON list")
    cases = []
    for item in payload:
        if not isinstance(item, Mapping):
            raise ValueError("benchmark case entries must be objects")
        cases.append(
            BenchmarkCase(
                id=str(item.get("id") or "").strip(),
                text=str(item.get("text") or ""),
                expected_action=str(item.get("expected_action") or ""),
                expected_handled=bool(item.get("expected_handled")),
            )
        )
    if not cases:
        raise ValueError("benchmark cases file is empty")
    return cases


def _percentile(values: list[float], percentile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round((len(ordered) - 1) * percentile)))
    return ordered[index]


def _summarize(values_ms: list[float]) -> dict[str, float]:
    if not values_ms:
        return {"count": 0, "min_ms": 0.0, "median_ms": 0.0, "p95_ms": 0.0, "max_ms": 0.0, "mean_ms": 0.0}
    return {
        "count": len(values_ms),
        "min_ms": min(values_ms),
        "median_ms": statistics.median(values_ms),
        "p95_ms": _percentile(values_ms, 0.95),
        "max_ms": max(values_ms),
        "mean_ms": statistics.fmean(values_ms),
    }


def _time_call(fn: Callable[[], Any]) -> tuple[float, Any]:
    start = time.perf_counter()
    result = fn()
    elapsed_ms = (time.perf_counter() - start) * 1000.0
    return elapsed_ms, result


def _case_result(case: BenchmarkCase, handled: bool, action: str, ok: bool, error: str = "") -> dict[str, object]:
    expected_ok = handled == case.expected_handled and (not handled or action == case.expected_action)
    return {
        "case_id": case.id,
        "handled": handled,
        "action": action,
        "expected_handled": case.expected_handled,
        "expected_action": case.expected_action,
        "ok": ok and expected_ok,
        "error": error,
    }


def _run_zeroturn_parse(cases: Iterable[BenchmarkCase], *, cwd: str, chat_id: int, iterations: int) -> dict[str, object]:
    bridge = ZeroTurnBridge(Profile(cwd=cwd), chat_id=chat_id)
    timings: list[float] = []
    case_results: list[dict[str, object]] = []
    for _ in range(iterations):
        for case in cases:
            elapsed_ms, request = _time_call(lambda c=case: bridge.parse(c.text))
            timings.append(elapsed_ms)
            handled = request is not None
            action = request.action if request is not None else ""
            case_results.append(_case_result(case, handled, action, True))
    return {"summary": _summarize(timings), "cases": case_results}


def _run_zeroturn_dispatch(cases: Iterable[BenchmarkCase], *, cwd: str, chat_id: int, iterations: int) -> dict[str, object]:
    bridge = ZeroTurnBridge(Profile(cwd=cwd), chat_id=chat_id)
    timings: list[float] = []
    case_results: list[dict[str, object]] = []
    for _ in range(iterations):
        for case in cases:
            def parse_and_dispatch() -> tuple[Optional[Any], Mapping[str, object]]:
                request = bridge.parse(case.text)
                if request is None:
                    return None, {"status": "no_match"}
                return request, dispatch_request(request, dry_run=True)

            elapsed_ms, result = _time_call(parse_and_dispatch)
            request, payload = result
            if request is None:
                timings.append(elapsed_ms)
                case_results.append(_case_result(case, False, "", True))
                continue
            timings.append(elapsed_ms)
            case_results.append(_case_result(case, True, request.action, payload_succeeded(payload), str(payload.get("error") or "")))
    return {"summary": _summarize(timings), "cases": case_results}


def _run_zeroturn_cli(cases: Iterable[BenchmarkCase], *, cwd: str, chat_id: int, iterations: int) -> dict[str, object]:
    timings: list[float] = []
    case_results: list[dict[str, object]] = []
    env = os.environ.copy()
    package_root = str(Path(__file__).resolve().parents[1])
    env["PYTHONPATH"] = package_root + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    for _ in range(iterations):
        for case in cases:
            command = [
                sys.executable,
                "-m",
                "zeroturn.cli",
                "dispatch",
                case.text,
                "--cwd",
                cwd,
                "--chat-id",
                str(chat_id),
                "--dry-run",
            ]
            elapsed_ms, result = _time_call(
                lambda cmd=command: subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=30, check=False, env=env)
            )
            timings.append(elapsed_ms)
            if case.expected_handled:
                ok = result.returncode == 0
                action = ""
                error = ""
                try:
                    payload = json.loads(result.stdout)
                    action = "browser-open" if payload.get("action") == "browser.open" else "file-create" if payload.get("action") == "file.create" else str(payload.get("action") or "")
                    error = str(payload.get("error") or "")
                except Exception:
                    error = (result.stderr or result.stdout).strip()
                case_results.append(_case_result(case, ok, action, ok, error))
            else:
                error = result.stderr.strip()
                try:
                    payload = json.loads(result.stdout)
                    status = str(payload.get("status") or "")
                except Exception:
                    status = ""
                    error = error or result.stdout.strip()
                ok = result.returncode == 2 and status == "no_match"
                case_results.append(_case_result(case, False, "", ok, error))
    return {"summary": _summarize(timings), "cases": case_results}


def _codex_prompt(case: BenchmarkCase) -> str:
    return (
        "Classify this local-agent request. Do not call tools, do not edit files, and do not run commands. "
        "Return only compact JSON with keys handled and action. "
        "Use action browser-open for explicit URL open requests, file-create for explicit text-file creation, "
        "or an empty string when the request is not a ZeroTurn fast path.\n\n"
        f"Request: {case.text}"
    )


def _load_json_object(text: str) -> Mapping[str, object]:
    decoder = json.JSONDecoder()
    stripped = text.strip()
    for index, char in enumerate(stripped):
        if char != "{":
            continue
        payload, _ = decoder.raw_decode(stripped[index:])
        if isinstance(payload, Mapping):
            return payload
    raise ValueError("no JSON object found")


def _run_codex_exec(
    cases: Iterable[BenchmarkCase],
    *,
    cwd: str,
    iterations: int,
    timeout_s: float,
) -> dict[str, object]:
    codex_path = shutil.which("codex")
    if not codex_path:
        return {"available": False, "summary": _summarize([]), "cases": [], "error": "codex CLI not found on PATH"}

    schema = {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "handled": {"type": "boolean"},
            "action": {"type": "string", "enum": ["browser-open", "file-create", ""]},
        },
        "required": ["handled", "action"],
    }
    with tempfile.NamedTemporaryFile("w", prefix="zeroturn-codex-schema-", suffix=".json", delete=False) as handle:
        json.dump(schema, handle)
        schema_path = handle.name

    timings: list[float] = []
    case_results: list[dict[str, object]] = []
    try:
        for _ in range(iterations):
            for case in cases:
                with tempfile.NamedTemporaryFile(prefix="zeroturn-codex-", suffix=".txt", delete=False) as handle:
                    output_path = handle.name
                command = [
                    codex_path,
                    "exec",
                    "--ephemeral",
                    "--skip-git-repo-check",
                    "--sandbox",
                    "read-only",
                    "--output-schema",
                    schema_path,
                    "--output-last-message",
                    output_path,
                    _codex_prompt(case),
                ]
                try:
                    elapsed_ms, result = _time_call(
                        lambda cmd=command: subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout_s, check=False)
                    )
                    timings.append(elapsed_ms)
                    output_text = Path(output_path).read_text(encoding="utf-8", errors="replace") if Path(output_path).exists() else ""
                    action = ""
                    handled = False
                    error = ""
                    ok = result.returncode == 0
                    try:
                        model_payload = _load_json_object(output_text)
                        handled = bool(model_payload.get("handled"))
                        action = str(model_payload.get("action") or "")
                    except Exception:
                        error = (result.stderr or output_text or result.stdout).strip()
                    case_results.append(_case_result(case, handled, action, ok, error[:500]))
                except subprocess.TimeoutExpired:
                    timings.append(timeout_s * 1000.0)
                    case_results.append(_case_result(case, False, "", False, f"codex timed out after {timeout_s}s"))
                finally:
                    try:
                        Path(output_path).unlink()
                    except OSError:
                        pass
    finally:
        try:
            Path(schema_path).unlink()
        except OSError:
            pass
    return {"available": True, "summary": _summarize(timings), "cases": case_results}


def _all_cases_ok(results: Mapping[str, Any]) -> bool:
    for section in ("zeroturn_parse", "zeroturn_dispatch_dry_run", "zeroturn_cli_dry_run", "codex_exec_classify"):
        payload = results.get(section)
        if not isinstance(payload, Mapping):
            continue
        for case in payload.get("cases", []):
            if isinstance(case, Mapping) and not case.get("ok"):
                return False
    return True


def run_benchmark(args: argparse.Namespace) -> dict[str, object]:
    cases = _load_cases(Path(args.cases))
    cwd = os.path.abspath(args.cwd)
    results: dict[str, object] = {
        "metadata": {
            "benchmark_version": 1,
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "python": sys.version,
            "platform": platform.platform(),
            "cwd": cwd,
            "iterations": args.iterations,
            "codex_iterations": args.codex_iterations if args.include_codex else 0,
        },
        "zeroturn_parse": _run_zeroturn_parse(cases, cwd=cwd, chat_id=args.chat_id, iterations=args.iterations),
        "zeroturn_dispatch_dry_run": _run_zeroturn_dispatch(cases, cwd=cwd, chat_id=args.chat_id, iterations=args.iterations),
        "zeroturn_cli_dry_run": _run_zeroturn_cli(cases, cwd=cwd, chat_id=args.chat_id, iterations=args.cli_iterations),
    }
    if args.include_codex:
        results["codex_exec_classify"] = _run_codex_exec(cases, cwd=cwd, iterations=args.codex_iterations, timeout_s=args.codex_timeout)

    dispatch_summary = results["zeroturn_dispatch_dry_run"]["summary"]  # type: ignore[index]
    cli_summary = results["zeroturn_cli_dry_run"]["summary"]  # type: ignore[index]
    comparison: dict[str, object] = {
        "zeroturn_dispatch_median_ms": dispatch_summary["median_ms"],  # type: ignore[index]
        "zeroturn_cli_median_ms": cli_summary["median_ms"],  # type: ignore[index]
    }
    codex_result = results.get("codex_exec_classify")
    if isinstance(codex_result, Mapping) and codex_result.get("available"):
        codex_summary = codex_result["summary"]  # type: ignore[index]
        codex_median = float(codex_summary["median_ms"])  # type: ignore[index]
        zt_median = float(dispatch_summary["median_ms"])  # type: ignore[index]
        comparison["codex_exec_median_ms"] = codex_median
        comparison["median_speedup_vs_codex_exec"] = codex_median / zt_median if zt_median > 0 else 0
    results["comparison"] = comparison
    results["ok"] = _all_cases_ok(results)
    return results


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark ZeroTurn fast paths against optional Codex model turns.")
    parser.add_argument("--cases", default=str(DEFAULT_CASES_PATH), help="Path to benchmark cases JSON.")
    parser.add_argument("--cwd", default=os.getcwd(), help="Workspace used for file-path resolution.")
    parser.add_argument("--chat-id", type=int, default=42)
    parser.add_argument("--iterations", type=int, default=50, help="Iterations for in-process ZeroTurn paths.")
    parser.add_argument("--cli-iterations", type=int, default=10, help="Iterations for ZeroTurn CLI subprocess path.")
    parser.add_argument("--include-codex", action="store_true", help="Also run real codex exec model-turn classification.")
    parser.add_argument("--codex-iterations", type=int, default=1)
    parser.add_argument("--codex-timeout", type=float, default=120.0)
    parser.add_argument("--output", default="", help="Optional JSON output path.")
    args = parser.parse_args(argv)

    results = run_benchmark(args)
    rendered = json.dumps(results, indent=2, sort_keys=True)
    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0 if results.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
