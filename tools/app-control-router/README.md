# App Control Router

Cross-platform deterministic app-control surface for ZeroTurn and local agents.

This `tools/app-control-router/run.py` path is a compatibility wrapper. The
canonical implementation is packaged under `zeroturn.app_control_router` so
`pip install .` keeps the router available to the `zeroturn` CLI.

The local LLM should interpret intent; this router performs the action through an OS provider and reports a concrete state:

- `succeeded`: action completed, such as `sent`, `opened`, or `created`
- `partial`: local draft or fallback artifact was created
- `blocked`: host permissions, desktop session, or provider support are missing
- `failed`: the provider attempted the action and hit an unexpected error

Every action result also includes a `confirmation` object:

- `status`: `verified`, `accepted`, `partial`, `dry-run`, `failed`, or `unverified`
- `verified`: boolean for whether the router found post-action evidence
- `method`: what was checked, such as mailbox subject search, filesystem existence, installed-app inventory, or OS open handoff
- `confidence`: `high`, `medium`, or `low`
- `evidence`: short human-readable facts for bridge chat confirmation

For email, the macOS path checks Mail state by subject after sending. A Sent mailbox match is high-confidence verification; Outbox or Drafts is reported as partial so the bridge can warn before retrying. File, note, spreadsheet, screenshot, and report actions verify the target path exists. App and browser open actions confirm that the OS accepted the launch/open handoff.

## Providers

- `macos`: uses macOS `open` directly for app/browser opening, with optional deeper workflows through local desktop helpers when present
- `windows`: uses PowerShell, shell open, Outlook COM where available, .NET screenshot capture, with local artifacts as fallback
- `linux`: uses `xdg-open`/`gio`, screenshot tools, LibreOffice when present, and local artifacts

## Air-Gap Verification

Use `airgap.verify` before taking a local agent deployment offline. It runs the provider's OS-specific readiness recipe:

- preflight checks
- installed-app route verification
- safe app open
- local browser open
- file creation
- screenshot capture
- note creation
- spreadsheet creation
- email dry-run

The report includes `airgap_ready`, `native_app_control_ready`, `provider_recipe`, `workflow_checks`, `required_failures`, and installed-app counts. `native_app_control_ready` is stricter than `airgap_ready`; it is false when a workflow passed through a fallback artifact.

## Examples

```bash
python3 tools/app-control-router/run.py preflight --format json
python3 tools/app-control-router/run.py capabilities --format json
python3 tools/app-control-router/run.py airgap.verify --path zeroturn-artifacts/app-control/airgap-verify.json --format json
python3 tools/app-control-router/run.py airgap.verify --path zeroturn-artifacts/app-control/airgap-dry-run.json --dry-run --format json
python3 tools/app-control-router/run.py email.send --to user@example.com --subject Test --body "Hello" --dry-run
python3 tools/app-control-router/run.py notes.create --title "Local note" --body "Created locally"
python3 tools/app-control-router/run.py spreadsheet.create --title "Local sheet" --body "Created locally"
```

Run `preflight` during deployment and only advertise capabilities whose checks are ready or have an acceptable fallback.

When adding a new action, update the packaged router under
`zeroturn/app_control_router/`, refresh this compatibility metadata if needed,
add smoke coverage, and update the fast-path docs if readiness behavior changes.
