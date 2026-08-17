# Changelog

All notable changes to the GKP OrcaSlicer Bridge are documented here. This
project is versioned independently from GKP - 3D Print Calculator.

## [0.1.0-alpha.1] - 2026-08-17

### Added

- Initial independent OrcaSlicer plugin component.
- Versioned bridge/job envelope contract snapshots.
- Strict channel-isolated bridge-manifest discovery.
- Bounded G-code statistics extraction and atomic local job handoff.
- Reproducible release archive, SHA-256 checksum and adapter manifest.
- Contract, parser, channel-isolation and release tests.

### Known limitations

- This is an alpha contract implementation. OrcaSlicer's current documented
  Python audit policy may block writes outside OrcaSlicer's permitted data or
  G-code directories. The plugin fails closed if the GKP job directory is not
  writable; it never installs or modifies OrcaSlicer itself.
- The documented post-processing context does not expose the original model
  path. Until a verified host-provided source name is available, the source
  file name must be configured explicitly and only its basename is exported.

