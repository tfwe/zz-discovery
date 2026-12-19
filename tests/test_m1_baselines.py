"""Tests for Milestone 1 baseline calibration suite."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

import zz_discovery
from zz_discovery.baselines import run_baselines, verify_baseline_ordering

EXPECTED_METHODS = (
    "Vanilla ZZ-CT",
    "Twisted ZZ-CT",
    "Insert + OCLL + PLL",
    "WV + PLL",
    "ZZ-A (Insert + ZBLL)",
)


class TestM1Baselines(unittest.TestCase):
    def test_run_baselines_contains_all_expected_methods(self) -> None:
        reports = run_baselines()
        self.assertEqual(set(reports.keys()), set(EXPECTED_METHODS))
        for name in EXPECTED_METHODS:
            report = reports[name]
            self.assertGreater(report.e_mcc_total, 0.0)
            self.assertGreater(report.total_cost, 0.0)
            self.assertGreater(report.n_algs, 0)
            serialized = json.dumps(report.to_dict())
            self.assertIsInstance(serialized, str)

    def test_baselines_have_zero_blind_collisions(self) -> None:
        reports = run_baselines()
        for name, report in reports.items():
            self.assertGreater(len(report.rec_breakdowns), 0, msg=name)
            for breakdown in report.rec_breakdowns:
                self.assertEqual(breakdown.v_blind, 0.0, msg=name)
                self.assertEqual(breakdown.collision_groups, 0, msg=name)

    def test_verify_baseline_ordering_passes(self) -> None:
        ok, messages = verify_baseline_ordering()
        self.assertTrue(ok)
        self.assertEqual(len(messages), 3)
        for msg in messages:
            self.assertTrue(msg.startswith("PASS:"), msg=msg)

    def test_baselines_are_reexported_from_package(self) -> None:
        self.assertIs(zz_discovery.run_baselines, run_baselines)
        self.assertIs(zz_discovery.verify_baseline_ordering, verify_baseline_ordering)

    def test_cli_exits_zero_and_prints_table(self) -> None:
        repo_root = Path(__file__).resolve().parent.parent
        result = subprocess.run(
            [sys.executable, "-m", "zz_discovery.baselines"],
            env={**os.environ, "PYTHONPATH": str(repo_root / "src")},
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertIn("| Method | Looks | Algs | E[MCC] | Rec | J(B=200) | J(free) |", result.stdout)
        for name in EXPECTED_METHODS:
            self.assertIn(name, result.stdout)
        self.assertGreaterEqual(result.stdout.count("PASS:"), 3)
        self.assertNotIn("FAIL:", result.stdout)


if __name__ == "__main__":
    unittest.main()
