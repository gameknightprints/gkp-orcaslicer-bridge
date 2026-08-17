from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from _load_plugin import load_plugin


plugin = load_plugin()


class GcodeStatsTests(unittest.TestCase):
    def _parse(self, text: str):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "part.gcode"
            path.write_text(text, encoding="utf-8")
            return plugin.parse_gcode_stats(path)

    def test_parses_orca_style_duration_and_multiple_material_weights(self):
        result = self._parse(
            "; estimated printing time (normal mode) = 1h 12m 3s\n"
            "; filament used [g] = 10.25, 2.75\n"
            "G1 X1 Y1\n"
        )
        self.assertEqual(result["printTimeSeconds"], 4323)
        self.assertEqual(result["materialWeightsGrams"], [10.25, 2.75])
        self.assertEqual(result["filamentWeightGrams"], 13.0)

    def test_parses_time_seconds_and_decimal_comma(self):
        result = self._parse(";TIME:90\n; total filament used [g] = 4,5\n")
        self.assertEqual(result["printTimeSeconds"], 90)
        self.assertEqual(result["filamentWeightGrams"], 4.5)

    def test_ignores_non_comment_content_and_missing_stats(self):
        self.assertEqual(self._parse("G1 X0 Y0\nM104 S200\n"), {})

    def test_duration_parser(self):
        self.assertEqual(plugin.parse_duration_seconds("2d 3h 4m 5s"), 183845)
        self.assertEqual(plugin.parse_duration_seconds("1.5h"), 5400)
        self.assertIsNone(plugin.parse_duration_seconds("unknown"))


if __name__ == "__main__":
    unittest.main()

