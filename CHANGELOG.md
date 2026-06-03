# Changelog

## 0.1.0 - 2026-05-01

- Extracted ZeroTurn as a standalone Python package.
- Added deterministic parsing for browser URL opens and text file creation.
- Added short-lived capability inspection caching.
- Packaged the app-control router inside the installable `zeroturn` package.
- Added macOS direct `browser.open` through the system `open` command.
- Added GitHub-ready docs, CI, license, and validation notes.
- Added a benchmark harness for proving fast-path latency against optional
  Codex model-turn baselines.
- Added a local benchmark result note showing a 127.86x median speedup for
  deterministic dispatch versus Codex model-turn classification on the proof
  machine.
- Added a local stdio MCP server entrypoint for Codex tool use.
- Fixed blocked and unsupported app-control router results so they exit
  non-zero.
