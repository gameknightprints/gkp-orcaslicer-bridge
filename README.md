# GKP OrcaSlicer Bridge

An independently versioned, open-source OrcaSlicer integration component for
the local GKP slicer bridge. It normalizes bounded slicer output into the public
GKP bridge job contract. It contains no proprietary GKP business logic.

- Current adapter version: **0.1.0-alpha.1**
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

The plugin uses OrcaSlicer's documented Python slicing-pipeline capability at
the G-code post-processing step. It:

1. Parses standard G-code comments for print time and filament usage.
2. Reads the public GKP bridge manifest for exactly one configured channel.
3. Creates a bounded, short-lived versioned job envelope using atomic file
   replacement.
4. Never includes a local source path, credentials or secrets.

The plugin is disabled by default. Its configuration must explicitly set:

```json
{
  "enabled": true,
  "channel": "gkp-test",
  "source_file_name": "example.3mf"
}
```

`source_file_name` must be a basename ending in `.3mf` or `.stl`. This alpha
does not guess the original model name from a generated G-code filename.

## Important OrcaSlicer limitation

The current documented OrcaSlicer Python audit policy permits plugin writes to
the OrcaSlicer data directory and G-code working directory. A direct write to
GKP's channel-specific job directory may therefore be rejected by the host.
This component fails closed and reports a recoverable error in that case. A
fully automatic handoff must not be claimed until the official plugin API
provides a documented compatible path or the current behavior is verified on a
supported OrcaSlicer release. GKP will not modify or redistribute OrcaSlicer to
bypass this boundary.

Official references:

- [OrcaSlicer plugin development](https://github.com/OrcaSlicer/OrcaSlicer_WIKI/blob/main/developer_reference/plugin_development/plugin_development.md)
- [Slicing pipeline API](https://github.com/OrcaSlicer/OrcaSlicer_WIKI/blob/main/developer_reference/plugin_development/api_reference/slicing.md)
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
