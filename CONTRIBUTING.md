# Contributing

Contributions are welcome when they preserve the separation between this
public adapter and proprietary GKP application logic.

Before opening a pull request:

1. Run `python -m unittest discover -s tests -v`.
2. Run `python scripts/build_release.py` and verify the deterministic archive.
3. Do not add pricing, CRM, licensing, Paddle, inventory or customer logic.
4. Do not copy, link, embed, compile, adapt or redistribute OrcaSlicer source.
5. Keep bridge compatibility tied to the published schema versions, never to a
   GKP application version.

