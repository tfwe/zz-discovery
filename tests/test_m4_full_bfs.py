"""Tests for Milestone 4 full-space ranking, real 3x3 solver integration, and updated seeds."""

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
        wv_pll = seed_wv_pll()

        # Confirm seeds are distinct and wv_pll has DFR=solved, FR=solved (21 PLLs).
        self.assertNotEqual(
            canonical_spec_hash(wv_pll),
            canonical_spec_hash(vanilla),
        )
        self.assertEqual(wv_pll.pieces["DFR"].perm, "solved")
        self.assertEqual(wv_pll.pieces["FR"].perm, "solved")

        wv_enum = bridge.enumerate_spec(wv_pll, hard_alg_budget=600)
        self.assertFalse(wv_enum["pruned"])
        self.assertEqual(wv_enum["step1_case_count"], 509)
        self.assertEqual(wv_enum["step2_case_count"], 21)

        for spec in (vanilla, twisted):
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

        wv_res = bridge.evaluate_candidate(
            wv_pll,
            config=EvaluatorConfig(),
            hard_alg_budget=600,
            top_k=3,
            max_cases_per_step=24,
            min_required_coverage=1.0,
        )
        self.assertFalse(wv_res.pruned)
        self.assertIsNotNone(wv_res.report)
        self.assertEqual(wv_res.step1_coverage, 1.0)
        self.assertEqual(wv_res.step2_coverage, 1.0)
        self.assertEqual(wv_res.min_coverage, 1.0)
        self.assertEqual(wv_res.unsolved_cases, 0)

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
                self.assertEqual(end._cp_rest, (5, 6, 7))
                self.assertEqual(end._ep_rest, (5, 6, 7, 8, 9, 10, 11))
                self.assertEqual(end.eo, (0, 0, 0, 0, 0))
                self.assertEqual(end.ep[4], 4)
                # Trangium Twisted ZZ-CT (dfr_virtual_twist=2):
                # - DFR piece in DFR slot: all corners CO=0 (PLL).
                # - DFR piece in U slot u: co[4]=2, co[u]=1, other U-slots CO=0 (Twisted TTLL).
                if end.cp[4] == 4:
                    self.assertEqual(end.co, (0, 0, 0, 0, 0))
                else:
                    self.assertEqual(end.co[4], 2)
                    dfr_pos = end.cp.index(4)
                    self.assertEqual(end.co[dfr_pos], 1)
                    self.assertEqual(tuple(sorted(end.co[:4])), (0, 0, 0, 1))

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
                self.assertEqual(end._cp_rest, (5, 6, 7))
                self.assertEqual(end._ep_rest, (5, 6, 7, 8, 9, 10, 11))
                self.assertIn(end, post_targets)

    def test_full_set_discovery_populates_multiple_map_elites_cells(self) -> None:
        cfg = DiscoveryConfig(
            generations=2,
            batch_size=3,
            hard_alg_budget=600,
            top_k=3,
            max_cases_per_step=24,
            min_required_coverage=1.0,
            seed=42,
        )
        archive, stats = run_discovery(cfg, eval_config=EvaluatorConfig())
        self.assertGreaterEqual(len(archive), 2)
        self.assertGreaterEqual(len(archive.pareto_frontier()), 1)
        self.assertGreaterEqual(stats.inserted, 2)


if __name__ == "__main__":
    unittest.main()
