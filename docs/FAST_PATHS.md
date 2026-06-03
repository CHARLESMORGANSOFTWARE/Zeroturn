# Fast Paths

ZeroTurn uses a simple rule: when intent is explicit and every required
parameter is present, the bridge owns recognition and dispatch.

Copyright (c) 2026 ZeroTurn contributors.

## Capability Inspection Cache

`CapabilityCache` wraps an inspector object that exposes:

```python
inspect(profile, *, sections)
```

Repeated calls with the same profile and section set reuse the snapshot until
the TTL expires. Pass `force_refresh=True` to bypass the cache for commands such
as `/capabilities refresh`.

## Browser Open

Recognized examples:

- `open https://example.com`
- `open https://example.com in Safari`
- `visit https://example.com using Chrome`

Dispatch target:

```text
app-control-router browser.open --url <url> [--app <browser>]
```

## File Create

Recognized examples:

- `create file report.md with body hello`
- `write notes.txt containing meeting notes`
- `make blank file draft.json`

Text file creation accepts these extensions:

```text
.csv .html .json .md .tsv .txt .yaml .yml
```

Bare filenames are written under:

```text
<profile.cwd>/zeroturn-artifacts/<chat-id>/app-control/
```

Relative and absolute paths are allowed only when they stay inside `profile.cwd`
or one of `profile.add_dirs`.

## Success Contract

`payload_succeeded()` treats these statuses as successful:

```text
ok opened created dry-run
```

The important fix from the source update is that `opened` is a successful local
app-control result for actions such as `browser.open`.
