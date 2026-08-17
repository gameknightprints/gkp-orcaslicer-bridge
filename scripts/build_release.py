"""Build a deterministic, hash-addressed release artifact."""

from __future__ import annotations

import hashlib
import json
import shutil
import zipfile
from pathlib import Path


ROOT = Path(__file__).parents[1]
VERSION = "0.1.0-alpha.1"
TAG = f"v{VERSION}"
ARTIFACT = f"gkp-orcaslicer-bridge-{VERSION}.zip"
DIST = ROOT / "dist"
RELEASE_FILES = (
    "plugin/gkp_orcaslicer_bridge.py",
    "schemas/adapter-manifest.schema.json",
    "schemas/bridge-manifest.schema.json",
    "schemas/external-slicer-job-v1.schema.json",
    "CHANGELOG.md",
    "LICENSE",
    "README.md",
    "SECURITY.md",
)
ZIP_TIMESTAMP = (2026, 8, 17, 0, 0, 0)


def build_release() -> dict:
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True)
    artifact_path = DIST / ARTIFACT

    with zipfile.ZipFile(artifact_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for relative in sorted(RELEASE_FILES):
            source = ROOT / relative
            info = zipfile.ZipInfo(relative, ZIP_TIMESTAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, source.read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)

    digest = hashlib.sha256(artifact_path.read_bytes()).hexdigest()
    checksum_path = DIST / f"{ARTIFACT}.sha256"
    checksum_path.write_text(f"{digest}  {ARTIFACT}\n", encoding="utf-8", newline="\n")

    manifest = {
        "schemaVersion": 1,
        "adapterId": "gkp-orcaslicer-bridge",
        "adapterVersion": VERSION,
        "slicerFamily": "orca-slicer",
        "minimumSlicerVersion": "2.4.3",
        "supportedBridgeManifestVersions": [1],
        "supportedJobSchemaVersions": [1],
        "supportedEnvelopeVersions": [1],
        "releaseRepository": "https://github.com/gameknightprints/gkp-orcaslicer-bridge",
        "releaseTag": TAG,
        "artifactFileName": ARTIFACT,
        "artifactSha256": digest,
    }
    (DIST / "adapter-manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return manifest


if __name__ == "__main__":
    result = build_release()
    print(json.dumps(result, indent=2))

