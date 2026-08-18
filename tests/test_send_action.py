from __future__ import annotations

import json
import types
import unittest

from _load_plugin import load_plugin


class SendToGkpActionTests(unittest.TestCase):
    def _active_plugin(self, plater):
        plugin = load_plugin(plater)
        pipeline = plugin.GkpSlicingPipeline()
        pipeline.get_config = lambda: json.dumps({"enabled": True, "channel": "gkp-test"})
        pipeline.on_load()
        return plugin, pipeline

    def test_plugin_registers_pipeline_and_speed_dial_action(self):
        plugin = load_plugin()
        plugin.GkpOrcaSlicerBridge().register_capabilities()
        self.assertEqual(
            plugin.orca._registered_capabilities,
            [plugin.GkpSlicingPipeline, plugin.GkpSendToGkpAction],
        )

    def test_schedules_host_owned_temporary_export(self):
        calls = []
        plater = types.SimpleNamespace(export_gcode_to_temp=lambda: calls.append(True) or True)
        plugin, pipeline = self._active_plugin(plater)
        plugin.capture_host_snapshot = lambda: {"fresh": True}
        try:
            result = plugin.GkpSendToGkpAction().execute()
            self.assertEqual(result["status"], "success")
            self.assertEqual(calls, [True])
            self.assertEqual(pipeline._slice_snapshot, {"fresh": True})
            self.assertEqual(
                json.loads(result["data"]),
                {
                    "adapterVersion": "0.3.0-alpha.1",
                    "channel": "gkp-test",
                    "scheduled": True,
                },
            )
        finally:
            pipeline.on_unload()

    def test_host_snapshot_reads_current_plate_and_full_preset_config(self):
        model = types.SimpleNamespace(objects=lambda: [], current_plate_index=lambda: 2)
        preset_bundle = types.SimpleNamespace(full_config_value=lambda key: f"value:{key}")
        plugin = load_plugin(model=model, preset_bundle=preset_bundle)

        snapshot = plugin.capture_host_snapshot(now_ms=1234)

        self.assertEqual(snapshot["capturedAtEpochMs"], 1234)
        self.assertEqual(snapshot["activePlateIndex"], 2)
        self.assertEqual(snapshot["objects"], [])
        self.assertEqual(
            snapshot["resolvedConfig"]["print_settings_id"],
            "value:print_settings_id",
        )

    def test_fails_closed_without_supported_host_api(self):
        plugin, pipeline = self._active_plugin(types.SimpleNamespace())
        plugin.capture_host_snapshot = lambda: {"fresh": True}
        try:
            result = plugin.GkpSendToGkpAction().execute()
            self.assertEqual(result["status"], "recoverable-error")
            self.assertIn("temporary-export API", result["message"])
        finally:
            pipeline.on_unload()

    def test_refuses_disabled_or_invalid_pipeline_configuration(self):
        calls = []
        plater = types.SimpleNamespace(export_gcode_to_temp=lambda: calls.append(True) or True)
        plugin = load_plugin(plater)
        plugin.capture_host_snapshot = lambda: {"fresh": True}
        pipeline = plugin.GkpSlicingPipeline()
        pipeline.on_load()
        try:
            for config in (
                {"enabled": False, "channel": "gkp-test"},
                {"enabled": True, "channel": "gkp-unknown"},
            ):
                pipeline.get_config = lambda config=config: json.dumps(config)
                result = plugin.GkpSendToGkpAction().execute()
                self.assertEqual(result["status"], "recoverable-error")
            self.assertEqual(calls, [])
        finally:
            pipeline.on_unload()


if __name__ == "__main__":
    unittest.main()
