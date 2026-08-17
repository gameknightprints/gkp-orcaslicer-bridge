# Security policy

## Supported versions

Only the latest release is supported. Alpha releases are intended for
controlled compatibility testing.

## Reporting a vulnerability

Please report vulnerabilities privately to `game.knight.prints@gmail.com`.
Do not include access tokens, passwords, customer data or local file paths.

## Security boundaries

- The plugin reads only the selected OrcaSlicer post-processing output and the
  public GKP bridge manifest for the explicitly configured channel.
- It never reads GKP databases, licensing data, customer data or credentials.
- It exports only bounded production totals and a source-file basename.
- It never executes commands received from a bridge job or manifest.
- It never falls back from one GKP channel to another.
- GKP must verify the release artifact SHA-256 against the separately published
  adapter manifest before installation.

