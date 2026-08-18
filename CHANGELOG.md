# Changelog

All notable changes to the GKP OrcaSlicer Bridge are documented here. This
project is versioned independently from GKP - 3D Print Calculator.

## [0.2.0-alpha.1] - 2026-08-18

### Added

- Current-slice model fingerprint, source basename and active-plate snapshot.
- Exact freshness binding across printer, process, material and plate settings.
- Rich v1 payloads with printer, process, plate, product and material context.
- Orca-owned, channel-isolated atomic spool compatible with GKP's pull receiver.
- Runtime proof against OrcaSlicer Nightly 2.5.0-dev and a real multi-volume 3MF.

### Changed

- Removed the manually configured `source_file_name`; ambiguous sources now fail closed.
- Replaced direct GKP job-directory writes with Orca-owned spool writes.
- Kept the adapter disabled by default and removed any unsupported wake claim.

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
