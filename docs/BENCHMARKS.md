# Benchmarks

ZeroTurn improves agent performance when it runs before Codex and handles
explicit local actions without a model turn.

## What We Measure

- `zeroturn_parse`: in-process intent recognition.
- `zeroturn_dispatch_dry_run`: in-process parse plus deterministic router
  dispatch with `--dry-run`.
- `zeroturn_cli_dry_run`: full CLI subprocess path.
- `codex_exec_classify`: optional real Codex model round trip that classifies
  the same request without tools or side effects.

The Codex path is optional because CI should not require an authenticated Codex
session. Local proof runs should include it.

## Run

```bash
zeroturn benchmark --iterations 100 --cli-iterations 20
```

With a real Codex baseline:

```bash
zeroturn benchmark \
  --iterations 100 \
  --cli-iterations 20 \
  --include-codex \
  --codex-iterations 3 \
  --output benchmarks/results/local-codex.json
```

## Interpreting Results

The most useful number is:

```text
comparison.median_speedup_vs_codex_exec
```

That ratio compares the median ZeroTurn deterministic dispatch time with the
median Codex model-turn classification time. A ratio above `1` means ZeroTurn is
faster for the fast-path cases. In practice, explicit browser/file operations
should be orders of magnitude faster because ZeroTurn avoids the model round
trip entirely.

See `docs/BENCHMARK_RESULTS.md` for the latest local proof run.

## Scope

This benchmark proves fast-path performance for explicit local actions. It does
not claim ZeroTurn is faster for ambiguous reasoning tasks; those should still
go to Codex.
