# Benchmark Results

Last sanitized local proof run: 2026-05-01 in a macOS development environment
with Python 3.9 and Codex CLI.

## Command

```bash
python3 -m zeroturn.cli benchmark \
  --iterations 20 \
  --cli-iterations 3 \
  --include-codex \
  --codex-iterations 1 \
  --codex-timeout 180 \
  --output benchmarks/results/local-codex.json
```

## Median Latency

| Path | Median | p95 | Count |
| --- | ---: | ---: | ---: |
| ZeroTurn parse | 0.012 ms | 0.063 ms | 100 |
| ZeroTurn parse + deterministic dispatch dry-run | 29.641 ms | 31.803 ms | 100 |
| ZeroTurn CLI dry-run | 64.043 ms | 65.476 ms | 15 |
| Codex exec model-turn classification | 3,789.852 ms | 3,935.602 ms | 5 |

Median speedup for deterministic dispatch versus the Codex model-turn baseline:
**127.86x**.

Correctness: all benchmark cases matched their expected action in ZeroTurn and
in the Codex baseline. The covered cases are explicit browser-open,
file-create, and no-match requests.

## Scope

This result proves the fast-path claim for parameter-complete local actions.
It does not claim ZeroTurn is faster for ambiguous planning, reasoning, or
multi-step coding tasks; those should continue to run through Codex.

Raw local benchmark outputs are intentionally ignored so public commits do not
publish machine paths, host details, or other environment-specific metadata.
