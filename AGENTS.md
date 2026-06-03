# ZeroTurn Agent Notes

Use ZeroTurn before a model turn when the user request is explicit,
parameter-complete, and maps to an allowlisted deterministic action.

Current direct fast paths:

- `browser.open`: `open https://example.com in Safari`
- `file.create`: `create file report.md with body hello`
- capability inspection cache with force-refresh support

If `zeroturn parse "$USER_TEXT"` returns `status=ok`, dispatch through ZeroTurn
and skip the model turn. If it returns `status=no_match`, continue through the
normal model path.

When Codex is already in a model turn and the `zeroturn` MCP server is
available, use `zeroturn_dispatch` for the same explicit browser/file actions,
or `zeroturn_parse` first when unsure.
