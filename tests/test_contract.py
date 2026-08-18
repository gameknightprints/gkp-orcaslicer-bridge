from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from _load_plugin import load_plugin


plugin = load_plugin()


class ContractTests(unittest.TestCase):
    def test_contract_versions_are_independent_of_gkp_application_version(self):
        self.assertEqual(plugin.JOB_SCHEMA_VERSION, 1)
        self.assertEqual(plugin.ENVELOPE_VERSION, 1)
        self.assertEqual(plugin.ADAPTER_VERSION, "0.3.0-alpha.1")
        self.assertFalse(hasattr(plugin, "GKP_APPLICATION_VERSION"))

    def test_source_detection_exports_only_one_safe_basename(self):
        objects = [{"sourceFileName": r"C:\models\part.3mf"}]
        self.assertEqual(plugin._snapshot_source_name(objects), "part.3mf")
        self.assertEqual(
            plugin._snapshot_source_name(objects + [{"sourceFileName": "/tmp/other.stl"}]),
            "",
        )
        self.assertEqual(plugin._snapshot_source_name([{"sourceFileName": "part.exe"}]), "")

    def test_spool_path_is_channel_isolated_and_rejects_unknown_channels(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(
                plugin.spool_directory("gkp-test", root),
                Path(root) / "OrcaSlicer" / "gkp-bridge" / "outbox" / "gkp-test",
            )
        with self.assertRaises(plugin.BridgeContractError):
            plugin.spool_directory("gkp-unknown", "C:/tmp")

    def test_spool_rejects_noncanonical_job_ids(self):
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaises(plugin.BridgeContractError):
                plugin.write_spool_envelope({"jobId": "not-a-uuid"}, "gkp-test", app_data=root)


if __name__ == "__main__":
    unittest.main()
