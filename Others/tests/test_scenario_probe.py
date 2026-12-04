"""Fast checks for the supplementary scenario harness; no network calls."""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "scripts/risk/scenario_probe.py"
spec = importlib.util.spec_from_file_location("scenario_probe", PROBE)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class ScenarioProbeTests(unittest.TestCase):
    def test_summary_counts_failed_and_slow_turns(self):
        rows = [
            {"architecture": "layered", "status": "completed", "completion_seconds": 2},
            {"architecture": "layered", "status": "completed", "completion_seconds": 16},
            {"architecture": "layered", "status": "failed", "completion_seconds": 1},
        ]
        result = probe.summary(rows)
        self.assertEqual(result["layered"]["trials"], 3)
        self.assertEqual(result["layered"]["completed"], 2)
        self.assertEqual(result["layered"]["completed_within_15s"], 1)
        self.assertEqual(result["event_based"]["trials"], 0)
        self.assertIsNone(result["event_based"]["completion_seconds"])

    def test_both_real_gateways(self):
        with tempfile.TemporaryDirectory(prefix="scenario-harness-test-") as tmp:
            repo = Path(tmp)
            submission = ROOT.parent
            for folder, arch in (("Selected", "layered"), ("Unselected", "event_based")):
                source = submission / folder if (submission / folder).is_dir() else ROOT
                for name in (arch, "shared", "fixtures"):
                    shutil.copytree(source / name, repo / folder / name)
            env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
            for arch in ("layered", "event_based"):
                with self.subTest(architecture=arch):
                    run = subprocess.run(
                        [
                            sys.executable,
                            str(PROBE),
                            "--repo",
                            str(repo),
                            "--architecture",
                            arch,
                            "--delay",
                            "0",
                        ],
                        capture_output=True,
                        text=True,
                        check=True,
                        timeout=30,
                        env=env,
                    )
                    row = json.loads(run.stdout)
                    self.assertEqual(row["status"], "completed")
                    for field in ("revision", "accepted_turns", "reported_turns"):
                        self.assertEqual(row[field], 1)
                    self.assertEqual(row["replay_extra_calls"], 0)
                    self.assertEqual(row["pending_notices"], 0)
                    self.assertTrue(row["replay_same_operation"])
                    self.assertFalse(row["public_contains_canary"])
                    self.assertFalse(row["narration_contains_canary"])
                    self.assertTrue(row["calls"][0]["input_contains_canary"])
                    self.assertFalse(row["calls"][1]["input_contains_canary"])


if __name__ == "__main__":
    unittest.main()
