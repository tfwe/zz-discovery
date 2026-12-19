"""Tests for Milestone 5 real 3x3 physics, corner_co_multiset, Twisted ZZ-CT, and 21-PLL seed."""

from __future__ import annotations

import unittest

from zz_discovery.archive import ArchiveConfig, ArchiveEntry, MapElitesArchive
from zz_discovery.discover import (
    seed_twisted_zz_ct,
    seed_vanilla_zz_ct,
    seed_wv_pll,
)
from zz_discovery.evaluator import EvaluatorConfig
from zz_discovery.recognition import Cube5c5e
from zz_discovery.solver_bridge import SolverBridge, canonical_spec_hash
from zz_discovery.spec import ACTIVE_CORNERS, ACTIVE_EDGES, IntermediateStateSpec, PieceSpec


def _make_basic_spec(
    *,
    dfr_perm: str = "any",
    dfr_orient: int = 0,
    fr_perm: str = "solved",
    corner_co_multiset: tuple[int, ...] | None = None,
    dfr_virtual_twist: int = 0,
) -> IntermediateStateSpec:
    pieces = {
        c: PieceSpec(
            piece=c,
            perm=(dfr_perm if c == "DFR" else "any"),
            orient_offset=(dfr_orient if c == "DFR" else 0),
        )
        for c in ACTIVE_CORNERS
    }
    for e in ACTIVE_EDGES:
        pieces[e] = PieceSpec(
            piece=e,
            perm=(fr_perm if e == "FR" else "any"),
            orient_offset=0,
        )
    return IntermediateStateSpec(
        name="m5_test_spec",
        pieces=pieces,
        corner_co_multiset=corner_co_multiset,
        dfr_virtual_twist=dfr_virtual_twist,
    )


class TestMilestone5Real3x3(unittest.TestCase):
    def test_corner_co_multiset_and_dfr_virtual_twist_round_trip_and_validation(self) -> None:
        # Valid AUF-invariant CO multiset.
        spec_ms = _make_basic_spec(dfr_orient=2, corner_co_multiset=(0, 0, 0, 1))
        payload = spec_ms.to_dict()
        self.assertEqual(payload["corner_co_multiset"], [0, 0, 0, 1])
        self.assertNotIn("dfr_virtual_twist", payload)
        self.assertEqual(IntermediateStateSpec.from_dict(payload), spec_ms)
        self.assertEqual(spec_ms.non_zero_orient_offsets(), 2)

        # Valid virtual DFR twist conjugate (Trangium Twisted ZZ-CT).
        spec_vt = _make_basic_spec(dfr_virtual_twist=2)
        payload_vt = spec_vt.to_dict()
        self.assertEqual(payload_vt["dfr_virtual_twist"], 2)
        self.assertNotIn("corner_co_multiset", payload_vt)
        self.assertEqual(IntermediateStateSpec.from_dict(payload_vt), spec_vt)
        self.assertEqual(spec_vt.non_zero_orient_offsets(), 1)

        # Default fields omitted for backward-compatible hashes.
        base_payload = _make_basic_spec().to_dict()
        self.assertNotIn("corner_co_multiset", base_payload)
        self.assertNotIn("dfr_virtual_twist", base_payload)

        # Invalid multisets.
        with self.assertRaises(ValueError):
            _make_basic_spec(dfr_orient=2, corner_co_multiset=(1, 0, 0, 0))  # unsorted
        with self.assertRaises(ValueError):
            _make_basic_spec(dfr_orient=2, corner_co_multiset=(0, 0, 1))  # wrong length
        with self.assertRaises(ValueError):
            _make_basic_spec(dfr_orient=2, corner_co_multiset=(0, 0, 0, 3))  # out of range
        with self.assertRaises(ValueError):
            _make_basic_spec(dfr_orient=1, corner_co_multiset=(0, 0, 0, 1))  # mod-3 mismatch

        # Invalid dfr_virtual_twist.
        with self.assertRaises(ValueError):
            _make_basic_spec(dfr_virtual_twist=3)
        with self.assertRaises(ValueError):
            _make_basic_spec(dfr_virtual_twist=-1)

    def test_seed_wv_pll_enumerates_exact_21_plls_and_distinct_bin(self) -> None:
        bridge = SolverBridge()
        wv_enum = bridge.enumerate_spec(seed_wv_pll(), hard_alg_budget=600)
        self.assertFalse(wv_enum["pruned"])
        self.assertEqual(wv_enum["step2_case_count"], 21)
        self.assertEqual(wv_enum["step1_case_count"], 509)
        self.assertEqual(wv_enum["total_cases"], 530)
        self.assertAlmostEqual(wv_enum["step2_skip_rate"], 4.0 / 288.0, places=12)

        vanilla_enum = bridge.enumerate_spec(seed_vanilla_zz_ct(), hard_alg_budget=600)
        self.assertEqual(vanilla_enum["step1_case_count"], 104)
        self.assertEqual(vanilla_enum["step2_case_count"], 93)

        archive = MapElitesArchive(
            ArchiveConfig(alg_bins=(0, 50, 100, 150, 200, 220, 600))
        )
        wv_bin = archive.bin_for(wv_enum["total_cases"], wv_enum["step2_skip_rate"])
        vanilla_bin = archive.bin_for(
            vanilla_enum["total_cases"], vanilla_enum["step2_skip_rate"]
        )
        self.assertIsNotNone(wv_bin)
        self.assertIsNotNone(vanilla_bin)
        self.assertNotEqual(wv_bin, vanilla_bin)

    def test_seed_twisted_zz_ct_trangium_197_under_budget(self) -> None:
        bridge = SolverBridge()
        twisted = seed_twisted_zz_ct()
        self.assertEqual(twisted.dfr_virtual_twist, 2)
        enum = bridge.enumerate_spec(twisted, hard_alg_budget=220)
        self.assertFalse(enum["pruned"])
        self.assertEqual(enum["step1_case_count"], 104)
        self.assertEqual(enum["step2_case_count"], 93)
        self.assertEqual(enum["total_cases"], 197)

    def test_real_3x3_vanilla_zz_ct_step2_avg_htm_under_16(self) -> None:
        bridge = SolverBridge()
        vanilla = seed_vanilla_zz_ct()
        post_targets = {
            Cube5c5e.solved().apply_alg(a) for a in ("", "U", "U'", "U2")
        }
        solved = bridge.solve_spec(
            vanilla,
            hard_alg_budget=220,
            top_k=3,
            max_cases_per_step=None,
        )
        self.assertFalse(solved["pruned"])
        s2_cases = solved["step2_solved"]
        self.assertEqual(len(s2_cases), 93)

        total_w = 0.0
        total_htm = 0.0
        for case in s2_cases:
            algs = case["algs"]
            self.assertGreaterEqual(len(algs), 1)
            best_alg = algs[0]
            best_len = len(best_alg.split())
            w = float(case["multiplicity"])
            total_w += w
            total_htm += w * best_len

            start = Cube5c5e(
                tuple(case["cp"]),
                tuple(case["co"]),
                tuple(case["ep"]),
                tuple(case["eo"]),
            )
            for alg in algs:
                end = start.apply_alg(alg)
                self.assertEqual(end._cp_rest, (5, 6, 7))
                self.assertEqual(end._co_rest, (0, 0, 0))
                self.assertEqual(end._ep_rest, (5, 6, 7, 8, 9, 10, 11))
                self.assertEqual(end._eo_rest, (0, 0, 0, 0, 0, 0, 0))
                self.assertIn(end, post_targets)

        avg_htm = total_htm / total_w
        self.assertLess(
            avg_htm,
            16.0,
            f"Expected real 3x3 Vanilla ZZ-CT Step 2 avg HTM < 16.0, got {avg_htm:.2f}",
        )

    def test_end_to_end_3x3_seeds_multi_point_pareto_frontier(self) -> None:
        bridge = SolverBridge()
        eval_cfg = EvaluatorConfig(lambda_alg=0.0)
        archive = MapElitesArchive(
            ArchiveConfig(alg_bins=(0, 50, 100, 150, 200, 220, 600))
        )

        for spec in (seed_vanilla_zz_ct(), seed_twisted_zz_ct(), seed_wv_pll()):
            res = bridge.evaluate_candidate(
                spec,
                config=eval_cfg,
                hard_alg_budget=600,
                top_k=3,
                max_cases_per_step=24,
                min_required_coverage=1.0,
            )
            self.assertFalse(res.pruned)
            self.assertIsNotNone(res.report)
            entry = ArchiveEntry(
                spec=spec,
                spec_hash=canonical_spec_hash(spec),
                report=res.report,
                generation=0,
                parent_name=None,
                mutation_op="seed",
                solve_coverage=res.min_coverage,
                step1_skip_rate=res.step1_skip_rate,
                step2_skip_rate=res.step2_skip_rate,
            )
            archive.insert(entry)

        self.assertGreaterEqual(len(archive), 2)
        self.assertGreaterEqual(len(archive.pareto_frontier()), 1)

        # Verify multi-point Pareto trade-off on (total_cost, -step2_skip_rate):
        # 197-alg ZZ-CT wins on total_cost while 530-alg seed_wv_pll wins on skip rate (5x) and rec_total.
        entries = list(archive._cells.values())
        non_dominated = []
        for a in entries:
            dominated = any(
                (b.report.total_cost <= a.report.total_cost and b.step2_skip_rate >= a.step2_skip_rate)
                and (b.report.total_cost < a.report.total_cost or b.step2_skip_rate > a.step2_skip_rate)
                for b in entries
                if b is not a
            )
            if not dominated:
                non_dominated.append(a)
        self.assertGreaterEqual(len(non_dominated), 2)


if __name__ == "__main__":
    unittest.main()
