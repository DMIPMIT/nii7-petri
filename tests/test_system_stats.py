import tempfile
import unittest
from pathlib import Path

from nii7.system_stats import SystemStats, format_uptime


class StatsTests(unittest.TestCase):
    def test_uptime_format(self):
        self.assertEqual(format_uptime(16320), "04:32")
        self.assertEqual(format_uptime(90061), "1D01:01")

    def test_snapshot_contains_required_keys_without_linux(self):
        values = SystemStats(proc_root=Path("/definitely/missing")).snapshot()
        self.assertEqual(set(values), {"cpu", "temp", "ram", "uptime", "disk", "disk_free"})
        self.assertGreaterEqual(values["disk"], 0.0)
        self.assertLessEqual(values["disk"], 100.0)
        self.assertGreater(values["disk_free"], 0)

    def test_linux_proc_values_are_parsed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "stat").write_text("cpu 100 0 100 800 0 0 0 0\n", encoding="ascii")
            (root / "meminfo").write_text(
                "MemTotal: 1000 kB\nMemAvailable: 250 kB\n", encoding="ascii"
            )
            (root / "uptime").write_text("16320.4 0\n", encoding="ascii")
            thermal = root / "thermal"
            thermal.write_text("47500\n", encoding="ascii")
            stats = SystemStats(proc_root=root, thermal_path=thermal)
            first = stats.snapshot()
            self.assertEqual(first["cpu"], 0.0)
            self.assertEqual(first["temp"], 47.5)
            self.assertEqual(first["ram"], 75.0)
            self.assertEqual(first["uptime"], 16320)
            (root / "stat").write_text("cpu 140 0 140 920 0 0 0 0\n", encoding="ascii")
            second = stats.snapshot()
            self.assertAlmostEqual(second["cpu"], 40.0)


if __name__ == "__main__":
    unittest.main()
