# Contributing

ZeroTurn should stay conservative. Add a fast path only when the user request is
explicit, parameter-complete, allowlisted, and covered by tests.

## Local Checks

```bash
python -m unittest discover -s tests
python -m zeroturn.app_control_router.tests.test_smoke
python -m zeroturn.cli parse "open https://example.com in Safari"
python -m zeroturn.cli dispatch "create file report.md with body hello" --cwd /tmp --chat-id 42 --dry-run
python -m zeroturn.cli benchmark --iterations 5 --cli-iterations 1
```

## Adding A Fast Path

1. Add parser coverage for accepted and rejected phrasing.
2. Add command-building and provider coverage.
3. Document required parameters and side effects.
4. Make dry-run possible where the provider supports it.
5. Keep ambiguous or incomplete requests on the normal model path.
