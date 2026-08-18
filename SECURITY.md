# Security policy

## Supported versions

Only the latest release is supported. Alpha releases are intended for
controlled compatibility testing.

## Reporting a vulnerability

Please report vulnerabilities privately to `game.knight.prints@gmail.com`.
Do not include access tokens, passwords, customer data or local file paths.

## Security boundaries

- The plugin reads only the current OrcaSlicer model/settings snapshot and its
  matching post-processing output.
- It never reads GKP databases, licensing data, customer data or credentials.
- It exports only bounded production context and a source-file basename.
- It writes only to OrcaSlicer's own channel-isolated spool and never executes
  commands received from a bridge job.
- It never falls back from one GKP channel to another.
- GKP must verify the release artifact SHA-256 against the separately published
  adapter manifest before installation.
