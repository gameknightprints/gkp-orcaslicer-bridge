from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from _load_plugin import load_plugin


plugin = load_plugin()


class FakeVolume:
    name = "Main body"

    def id(self):
        return 11

    def type(self):
        return "model-part"

    def facets_count(self):
        return 120

    def volume(self):
        return 42.5


class FakeObject:
    name = "Assembly"
    input_file = r"C:\models\Citroen Accent Cover.3mf"
    module_name = ""

    def id(self):
        return 7

    def instance_count(self):
        return 1

    def volumes(self):
        return [FakeVolume()]


class FakeModel:
    def objects(self):
        return [FakeObject()]

    def current_plate_index(self):
        return 0


class FakePrint:
    def model(self):
        return FakeModel()


class FakeContext:
    def __init__(self, step, gcode_path=""):
        self.step = step
        self.print = FakePrint()
        self.gcode_path = gcode_path
        self.orca_version = "2.5.0-dev"
        self._values = {
            "print_settings_id": "0.12mm Standard",
            "printer_settings_id": "FF C5",
            "printer_model": "Flashforge Adventurer 5M Pro",
            "nozzle_diameter": "0.4",
            "curr_bed_type": "Textured PEI Plate",
            "bed_type": "Textured PEI Plate",
            "filament_settings_id": "ASA Black;ASA Red",
            "filament_type": "ASA;ASA",
            "filament_colour": "#111111;#cc0000",
            "filament_density": "1.04;1.04",
            "layer_height": "0.12",
            "sparse_infill_density": "15%",
            "wall_loops": "3",
            "enable_support": "1",
            "plate_name": "Main plate",
        }

    def config_value(self, key):
        return self._values[key]

    def cancelled(self):
        return False


class SnapshotSpoolTests(unittest.TestCase):
    def test_snapshot_is_current_and_binds_plate_settings_and_source(self):
        ctx = FakeContext("post-slice")
        snapshot = plugin.capture_slice_snapshot(ctx, now_ms=1000)
        export_config = plugin._config_values(ctx, plugin.PIPELINE_CONFIG_KEYS)

        self.assertEqual(snapshot["activePlateIndex"], 0)
        self.assertEqual(snapshot["sourceFileName"], "Citroen Accent Cover.3mf")
        self.assertEqual(len(snapshot["modelFingerprintSha256"]), 64)
        self.assertTrue(plugin.snapshot_matches_export(snapshot, export_config, now_ms=2000))

        export_config["plate_name"] = "Another plate"
        self.assertFalse(plugin.snapshot_matches_export(snapshot, export_config, now_ms=2000))
        self.assertFalse(plugin.snapshot_matches_export(snapshot, snapshot["resolvedConfig"], now_ms=901001))

    def test_snapshot_fails_closed_on_config_read_error_or_ambiguous_source(self):
        ctx = FakeContext("post-slice")
        snapshot = plugin.capture_slice_snapshot(ctx, now_ms=1000)
        export_config = plugin._config_values(ctx, plugin.PIPELINE_CONFIG_KEYS)
        export_config["layer_height"] = {"error": "RuntimeError"}
        self.assertFalse(plugin.snapshot_matches_export(snapshot, export_config, now_ms=2000))

        objects = [
            {"sourceFileName": "one.3mf"},
            {"sourceFileName": "two.stl"},
        ]
        self.assertEqual(plugin._snapshot_source_name(objects), "")

    def test_payload_preserves_material_indexes_and_production_context(self):
        ctx = FakeContext("post-slice")
        snapshot = plugin.capture_slice_snapshot(ctx, now_ms=1000)
        config = plugin._config_values(ctx, plugin.PIPELINE_CONFIG_KEYS)
        payload = plugin.build_snapshot_job_payload(
            ctx=ctx,
            facts={
                "estimatedPrintTime": "17m 20s",
                "totalFilamentWeightG": "4.49",
                "filamentUsedG": "0.60, 3.89, 0, 0",
                "filamentUsedCm3": "0.58, 3.74, 0, 0",
            },
            config=config,
            snapshot=snapshot,
            job_id="53a8d382-66e6-49aa-b282-9ef87284df8f",
        )

        self.assertEqual(payload["totals"], {"printTimeSeconds": 1040, "filamentWeightGrams": 4.49})
        self.assertEqual([item["id"] for item in payload["materials"]], ["material-1", "material-2"])
        self.assertEqual(payload["materials"][1]["profileName"], "ASA Red")
        self.assertEqual(payload["plates"][0]["name"], "Main plate")
        self.assertEqual(payload["sourceFile"]["name"], "Citroen Accent Cover.3mf")

    def test_atomic_spool_is_channel_isolated_and_short_lived(self):
        with tempfile.TemporaryDirectory() as root:
            payload = {
                "schemaVersion": 1,
                "jobId": "53a8d382-66e6-49aa-b282-9ef87284df8f",
                "slicer": {"id": "orca-slicer", "name": "OrcaSlicer", "version": "2.5.0-dev"},
                "sourceFile": {"name": "part.3mf", "classification": "3mf-sliced"},
                "materials": [{"id": "material-1", "name": "ASA", "weightGrams": 2.5}],
                "totals": {"printTimeSeconds": 120, "filamentWeightGrams": 2.5},
            }
            target = plugin.write_spool_envelope(payload, "gkp-test", app_data=root, now_ms=5000)
            self.assertEqual(target.parent, Path(root) / "OrcaSlicer" / "gkp-bridge" / "outbox" / "gkp-test")
            self.assertEqual(list(target.parent.glob("*.tmp")), [])
            envelope = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual(envelope["expiresAt"], 305000)
            self.assertEqual(envelope["payload"]["jobId"], envelope["jobId"])

    def test_pipeline_consumes_snapshot_once_and_writes_no_path_in_result(self):
        with tempfile.TemporaryDirectory() as root:
            gcode = Path(root) / "part.gcode"
            gcode.write_text(
                "; total estimated time: 1m 30s\n"
                "; total filament weight [g]: 2.50\n"
                "; filament used [g] = 2.50\n",
                encoding="utf-8",
            )
            pipeline = plugin.GkpSlicingPipeline()
            pipeline.get_config = lambda: json.dumps({"enabled": True, "channel": "gkp-test"})
            ctx = FakeContext(plugin.orca.slicing.Step.posSlice, str(gcode))
            self.assertEqual(pipeline.execute(ctx)["status"], "success")
            ctx.step = plugin.orca.slicing.Step.psGCodePostProcess
            with patch.dict(os.environ, {"APPDATA": root}):
                result = pipeline.execute(ctx)
            self.assertEqual(result["status"], "success")
            data = json.loads(result["data"])
            self.assertEqual(data["channel"], "gkp-test")
            self.assertNotIn("path", result["data"].lower())
            self.assertIsNone(pipeline._slice_snapshot)
            self.assertEqual(len(list((Path(root) / "OrcaSlicer" / "gkp-bridge" / "outbox" / "gkp-test").glob("*.json"))), 1)


if __name__ == "__main__":
    unittest.main()
