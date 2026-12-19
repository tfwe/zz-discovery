"""Tests for Milestone 4 full-space ranking, hybrid MITM+Macro-BFS solver, and full-set seeds."""

from __future__ import annotations

import unittest

from zz_discovery.discover import (
    DiscoveryConfig,
    run_discovery,
    seed_twisted_zz_ct,
    seed_vanilla_zz_ct,
    seed_wv_pll,
)
from zz_discovery.evaluator import EvaluatorConfig
from zz_discovery.recognition import Cube5c5e
from zz_discovery.solver_bridge import SolverBridge, canonical_spec_hash


class TestMilestone4FullSpaceSolver(unittest.TestCase):
    def test_all_three_seeds_achieve_full_coverage_uncapped(self) -> None:
        bridge = SolverBridge()
        vanilla = seed_vanilla_zz_ct()
        twisted = seed_twisted_zz_ct()
        corner_first = seed_wv_pll()

        # Confirm corner-first seed is distinct from Vanilla ZZ-CT.
        self.assertNotEqual(
            canonical_spec_hash(corner_first),
            canonical_spec_hash(vanilla),
        )
        self.assertEqual(corner_first.pieces["DFR"].perm, "solved")
        self.assertEqual(corner_first.pieces["FR"].perm, "any")

        for spec in (vanilla, twisted, corner_first):
            with self.subTest(seed=spec.name):
                res = bridge.evaluate_candidate(
                    spec,
                    config=EvaluatorConfig(),
                    hard_alg_budget=220,
                    top_k=3,
                    max_cases_per_step=None,
                    min_required_coverage=1.0,
                )
                self.assertFalse(res.pruned)
                self.assertIsNotNone(res.report)
                self.assertEqual(res.step1_coverage, 1.0)
                self.assertEqual(res.step2_coverage, 1.0)
                self.assertEqual(res.min_coverage, 1.0)
                self.assertEqual(res.unsolved_cases, 0)

    def test_rudf_returned_algs_verified_via_apply_alg(self) -> None:
        bridge = SolverBridge()
        spec = seed_twisted_zz_ct()
        allowed_faces = {"R", "U", "D", "F"}
        post_targets = {
            Cube5c5e.solved().apply_alg(a) for a in ("", "U", "U'", "U2")
        }

        solved = bridge.solve_spec(
            spec,
            hard_alg_budget=220,
            top_k=3,
            max_cases_per_step=10,
        )
        self.assertFalse(solved["pruned"])
        self.assertEqual(len(solved["step1_solved"]), 10)
        self.assertEqual(len(solved["step2_solved"]), 10)

        for case in solved["step1_solved"]:
            self.assertGreaterEqual(len(case["algs"]), 1)
            start = Cube5c5e(
                tuple(case["cp"]),
                tuple(case["co"]),
                tuple(case["ep"]),
                tuple(case["eo"]),
            )
            for alg in case["algs"]:
                for tok in alg.split():
                    self.assertIn(tok[0], allowed_faces)
                end = start.apply_alg(alg)
                self.assertEqual(end.eo, (0, 0, 0, 0, 0))
                self.assertEqual(end.ep[4], 4)
                # Twisted ZZ-CT: DFR orient_offset=2, U-layer corners orient_offset=1.
                for slot in range(5):
                    piece = end.cp[slot]
                    expected_co = 2 if piece == 4 else 1
                    self.assertEqual(end.co[slot], expected_co)

        for case in solved["step2_solved"]:
            self.assertGreaterEqual(len(case["algs"]), 1)
            start = Cube5c5e(
                tuple(case["cp"]),
                tuple(case["co"]),
                tuple(case["ep"]),
                tuple(case["eo"]),
            )
            for alg in case["algs"]:
                for tok in alg.split():
                    self.assertIn(tok[0], allowed_faces)
                end = start.apply_alg(alg)
                self.assertIn(end, post_targets)

    def test_full_set_discovery_populates_multiple_map_elites_cells(self) -> None:
        cfg = DiscoveryConfig(
            generations=2,
            batch_size=3,
            hard_alg_budget=220,
            top_k=3,
            max_cases_per_step=None,
            min_required_coverage=1.0,
            seed=42,
        )
        archive, stats = run_discovery(cfg, eval_config=EvaluatorConfig())
        self.assertGreaterEqual(len(archive), 2)
        self.assertGreaterEqual(len(archive.pareto_frontier()), 1)
        self.assertGreaterEqual(stats.inserted, 2)


if __name__ == "__main__":
    unittest.main()
