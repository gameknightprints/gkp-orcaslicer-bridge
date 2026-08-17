from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from _load_plugin import load_plugin


plugin = load_plugin()


def valid_manifest(job_directory: Path) -> dict:
    return {
        "envelopeVersion": 1,
        "jobDirectory": str(job_directory),
        "jobSchemaVersion": 1,
        "maxEnvelopeBytes": 540672,
        "maxPayloadBytes": 524288,
        "protocolScheme": "gkp",
        "protocolUrlTemplate": "gkp://slicer/import?job={jobId}",
        "schemaVersion": 1,
        "ttlSeconds": 300,
        "updatedAt": "2026-08-17T00:00:00.000Z",
    }


class ContractTests(unittest.TestCase):
    def test_source_name_rejects_paths_and_unknown_extensions(self):
        for value in (r"C:\models\part.3mf", "../part.stl", "part.exe"):
            with self.subTest(value=value), self.assertRaises(plugin.BridgeContractError):
                plugin.normalize_source_file_name(value)

    def test_manifest_is_exact_and_channel_isolated(self):
        with tempfile.TemporaryDirectory() as root:
            job_directory = Path(root) / "gkp-test"
            manifest_file = Path(root) / "manifest.json"
            manifest_file.write_text(json.dumps(valid_manifest(job_directory)), encoding="utf-8")
            result = plugin.load_bridge_manifest(manifest_file, "gkp-test")
            self.assertEqual(result["jobDirectory"], str(job_directory))

            wrong = valid_manifest(Path(root) / "gkp-beta")
            manifest_file.write_text(json.dumps(wrong), encoding="utf-8")
            with self.assertRaises(plugin.BridgeContractError):
                plugin.load_bridge_manifest(manifest_file, "gkp-test")

    def test_manifest_rejects_unknown_fields_and_contract_versions(self):
        with tempfile.TemporaryDirectory() as root:
            manifest_file = Path(root) / "manifest.json"
            manifest = valid_manifest(Path(root) / "gkp-test")
            manifest["gkpApplicationVersion"] = "1.0.37"
            manifest_file.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(plugin.BridgeContractError):
                plugin.load_bridge_manifest(manifest_file, "gkp-test")

            manifest.pop("gkpApplicationVersion")
            manifest["jobSchemaVersion"] = 2
            manifest_file.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(plugin.BridgeContractError):
                plugin.load_bridge_manifest(manifest_file, "gkp-test")

    def test_payload_contains_no_paths_or_business_logic(self):
        payload = plugin.build_job_payload(
            {"printTimeSeconds": 3600, "materialWeightsGrams": [12.5]},
            "part.3mf",
            "2.4.3",
        )
        serialized = json.dumps(payload).lower()
        for forbidden in (
            "filepath",
            "customer",
            "paddle",
            "price",
            "profit",
            "license",
            "inventory",
            "token",
            "secret",
        ):
            self.assertNotIn(forbidden, serialized)
        self.assertEqual(payload["sourceFile"]["name"], "part.3mf")

    def test_envelope_versioning_is_independent_of_gkp_version(self):
        payload = plugin.build_job_payload({"printTimeSeconds": 60}, "part.stl")
        envelope = plugin.build_job_envelope(payload, 300, now_ms=1000)
        self.assertEqual(envelope["envelopeVersion"], 1)
        self.assertEqual(envelope["payload"]["schemaVersion"], 1)
        self.assertEqual(envelope["expiresAt"], 301000)
        self.assertNotIn("gkpVersion", envelope)


if __name__ == "__main__":
    unittest.main()

