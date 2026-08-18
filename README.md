# GKP OrcaSlicer Bridge

An independently versioned, open-source OrcaSlicer integration component for
the local GKP slicer bridge. It normalizes bounded slicer output into the public
GKP bridge job contract. It contains no proprietary GKP business logic.

- Current development adapter version: **0.3.0-alpha.1**
- License: **MIT**
- Compatibility: bridge manifest `1`, external slicer job `1`, envelope `1`

## Architectural boundary

This repository is deliberately separate from GKP - 3D Print Calculator.

- Adapter and GKP application versions are independent.
- Compatibility is decided only by the bridge schema/version contract.
- The adapter contains no pricing, profit, CRM, Paddle, licensing, inventory,
  customer-data or other proprietary GKP logic.
- OrcaSlicer remains an external AGPL application. This project does not copy,
  link, embed, compile, adapt or redistribute OrcaSlicer source code.
- GKP may install only a published release artifact after independently
  verifying its SHA-256 against `adapter-manifest.json`.

## What the alpha does

The plugin uses OrcaSlicer's documented Python slicing-pipeline capability. It:

1. Captures a single-use model, active-plate and resolved-settings snapshot
   during the current slice.
2. Requires the export-time settings to match that fresh snapshot exactly.
3. Parses standard G-code comments for final time and per-material usage.
4. Writes a bounded five-minute envelope atomically to OrcaSlicer's own,
   channel-isolated GKP spool.
5. Never modifies G-code or includes a local source path, credentials or secrets.

The plugin is disabled by default. Its configuration must explicitly set:

```json
{
  "enabled": true,
  "channel": "gkp-test"
}
```

The channel must be exactly `gkp`, `gkp-beta`, or `gkp-test`; the adapter never
falls back between them. The source basename is obtained from Orca's current
model. Ambiguous sources, stale snapshots and changed plate/settings fail closed.

## Important OrcaSlicer limitation

The adapter writes only below OrcaSlicer's own data directory. GKP can consume
that spool while it is running, but this alpha does not wake a closed GKP app.
The adapter fails closed if Orca's audit policy rejects the write. GKP will not
modify or redistribute OrcaSlicer to bypass this boundary.

## One-click action development

Version `0.3.0-alpha.1` registers a documented Script capability named
`Send to GKP`. It validates the already configured and active slicing-pipeline
capability, then calls Orca's narrow `Plater.export_gcode_to_temp()` host method.
That method is proposed upstream and is intentionally responsible for choosing,
owning, and deleting the temporary G-code path. The adapter never supplies an
arbitrary destination and does not automate Orca's UI.

On Orca builds without that public method, the action fails closed with a clear
recoverable message. The existing export-triggered `0.2.0-alpha.1` flow remains
the supported released behavior until the upstream host API is available and
verified. The generic API proposal is tracked in
[OrcaSlicer/OrcaSlicer#15284](https://github.com/OrcaSlicer/OrcaSlicer/pull/15284).

Official references:

- [OrcaSlicer plugin development](https://github.com/OrcaSlicer/OrcaSlicer_WIKI/blob/main/developer_reference/plugin_development/plugin_development.md)
- [Slicing pipeline API](https://github.com/OrcaSlicer/OrcaSlicer_WIKI/blob/main/developer_reference/plugin_development/api_reference/slicing.md)
- [Actions Speed Dial](https://github.com/OrcaSlicer/OrcaSlicer_WIKI/blob/main/plugins/plugins_speed_dial.md)
- [Plugin audit hook](https://github.com/OrcaSlicer/OrcaSlicer_WIKI/blob/main/developer_reference/plugin_development/plugin_audit_hook.md)

## Development

Requires Python 3.12 or newer.

```powershell
python -m unittest discover -s tests -v
python scripts/build_release.py
```

The build writes three release assets to `dist/`:

- `gkp-orcaslicer-bridge-<version>.zip`
- `gkp-orcaslicer-bridge-<version>.zip.sha256`
- `adapter-manifest.json`

The archive is deterministic: identical source content produces the same
SHA-256 on every build.
