# Roadmap

The standalone product should stay conservative: add deterministic actions only
when the user request is explicit, parameter-complete, and covered by tests.

1. Direct `screenshot.capture` for "take a screenshot" and "send screenshot".
2. Direct artifact relay for "send latest artifact" and "send <path>".
3. Read-only `contacts.lookup`.
4. Explicit `calendar.create_event` with required title/date/time.
5. Allowlisted `mcp.call` with schema validation.

Each new fast path should include:

- parser coverage for accepted and rejected phrasing
- command-building coverage
- success/failure rendering coverage
- a no-side-effect dry-run mode where the provider supports it
- docs that state required parameters and side effects

