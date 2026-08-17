from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from _load_plugin import load_plugin
from test_contract import valid_manifest


plugin = load_plugin()


class HandoffTests(unittest.TestCase):
    def test_atomic_handoff_writes_only_final_json(self):
        with tempfile.TemporaryDirectory() as root:
            destination = Path(root) / "gkp-test"
            manifest = valid_manifest(destination)
            payload = plugin.build_job_payload(
                {"printTimeSeconds": 120, "materialWeightsGrams": [3.25]},
                "part.3mf",
            )
            envelope = plugin.build_job_envelope(payload, 300, now_ms=5000)
            result = plugin.write_job_atomically(manifest, envelope)

            self.assertEqual(result.parent, destination)
            self.assertEqual(list(destination.glob("*.tmp")), [])
            saved = json.loads(result.read_text(encoding="utf-8"))
            self.assertEqual(saved["jobId"], envelope["jobId"])
            self.assertEqual(saved["payload"]["jobId"], envelope["jobId"])

    def test_handoff_honors_payload_limit(self):
        with tempfile.TemporaryDirectory() as root:
            manifest = valid_manifest(Path(root) / "gkp-test")
            manifest["maxPayloadBytes"] = 10
            payload = plugin.build_job_payload({"printTimeSeconds": 120}, "part.stl")
            envelope = plugin.build_job_envelope(payload, 300)
            with self.assertRaises(plugin.BridgeContractError):
                plugin.write_job_atomically(manifest, envelope)


if __name__ == "__main__":
    unittest.main()

