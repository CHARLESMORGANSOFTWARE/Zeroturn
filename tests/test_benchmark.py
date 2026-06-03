from __future__ import annotations

import tempfile
import unittest
from unittest import mock

from zeroturn import benchmark


class BenchmarkHarnessTests(unittest.TestCase):
    def test_benchmark_runs_without_codex(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            args = benchmark.argparse.Namespace(
                cases=str(benchmark.DEFAULT_CASES_PATH),
                cwd=tmpdir,
                chat_id=42,
                iterations=2,
                cli_iterations=1,
                include_codex=False,
                codex_iterations=0,
                codex_timeout=5.0,
                output="",
            )
            results = benchmark.run_benchmark(args)

        self.assertTrue(results["ok"])
        self.assertIn("zeroturn_dispatch_dry_run", results)
        self.assertGreater(results["comparison"]["zeroturn_dispatch_median_ms"], 0)

    def test_codex_json_parser_accepts_wrapped_json(self) -> None:
        payload = benchmark._load_json_object('```json\n{"handled": true, "action": "browser-open"}\n```')

        self.assertEqual(payload["action"], "browser-open")

    def test_cli_benchmark_rejects_crashed_no_match_case(self) -> None:
        completed = benchmark.subprocess.CompletedProcess(
            args=["zeroturn"],
            returncode=1,
            stdout="",
            stderr="boom",
        )
        case = benchmark.BenchmarkCase(
            id="ambiguous",
            text="help me think through a release plan",
            expected_action="",
            expected_handled=False,
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            with mock.patch.object(benchmark.subprocess, "run", return_value=completed):
                results = benchmark._run_zeroturn_cli([case], cwd=tmpdir, chat_id=42, iterations=1)

        self.assertFalse(results["cases"][0]["ok"])


if __name__ == "__main__":
    unittest.main()
