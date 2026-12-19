"""Tests for Milestone 2 Rust 5c/5e enumerator, solver CLI, and Python bridge."""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import zz_discovery
from zz_discovery.evaluator import EvaluationReport, EvaluatorConfig
from zz_discovery.recognition import Cube5c5e
from zz_discovery.solver_bridge import SolverBridge, find_solver_binary
from zz_discovery.spec import (
    ACTIVE_CORNERS,
    ACTIVE_EDGES,
    IntermediateStateSpec,
    MethodSpec,
    PieceSpec,
)


def _make_spec(
    name: str,
    *,
    corner_perm: str = "any",
    edge_perm: str = "any",
    dfr_perm: str = "any",
    dfr_offset: int = 0,
    ufr_offset: int = 0,
    piece_separation: tuple[tuple[str, ...], ...] = (),
    step1_gens: tuple[str, ...] = ("R", "U", "D"),
    step2_gens: tuple[str, ...] = ("R", "U", "D"),
) -> IntermediateStateSpec:
    pieces: dict[str, PieceSpec] = {}
    for c in ACTIVE_CORNERS:
        if c == "DFR":
            pieces[c] = PieceSpec(piece=c, perm=dfr_perm, orient_offset=dfr_offset)
        elif c == "UFR":
            pieces[c] = PieceSpec(piece=c, perm=corner_perm, orient_offset=ufr_offset)
        else:
            pieces[c] = PieceSpec(piece=c, perm=corner_perm, orient_offset=0)
    for e in ACTIVE_EDGES:
        if e == "FR":
            pieces[e] = PieceSpec(piece=e, perm="solved", orient_offset=0)
        else:
            pieces[e] = PieceSpec(piece=e, perm=edge_perm, orient_offset=0)
    return IntermediateStateSpec(
        name=name,
        pieces=pieces,
        piece_separation=piece_separation,
        step1_gens=step1_gens,
        step2_gens=step2_gens,
        allowed_pre_adjust=("", "U", "U'", "U2"),
        allowed_post_adjust=("", "U", "U'", "U2"),
    )


class TestM2SolverBridge(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.bridge = SolverBridge()

    def test_lazy_reexports_from_package(self) -> None:
        self.assertIs(zz_discovery.SolverBridge, SolverBridge)
        self.assertIs(zz_discovery.find_solver_binary, find_solver_binary)

    def test_find_solver_binary_respects_env_override(self) -> None:
        with tempfile.NamedTemporaryFile(delete=False) as tmp:
            tmp_path = Path(tmp.name)
        try:
            with patch.dict(os.environ, {"ZZ_SOLVER_BIN": str(tmp_path)}):
                self.assertEqual(find_solver_binary(), tmp_path)
            with patch.dict(os.environ, {"ZZ_SOLVER_BIN": str(tmp_path) + ".missing"}):
                with self.assertRaises(FileNotFoundError):
                    find_solver_binary()
        finally:
            tmp_path.unlink(missing_ok=True)

    def test_cross_language_parity_over_25_algs(self) -> None:
        algs = (
            "",
            "R",
            "U",
            "F",
            "D",
            "L",
            "B",
            "R'",
            "U'",
            "F'",
            "D'",
            "L'",
            "B'",
            "R2",
            "U2",
            "F2",
            "D2",
            "L2",
            "B2",
            "R U R' U'",  # Sexy move
            "R U R' U R U2 R'",  # Sune
            "R U R' U' R' F R2 U' R' U' R U R' F'",  # T-Perm
            "R U R' F' R U R' U' R' F R2 U' R'",  # J-Perm (Jb)
            "R U' R U R U R U' R' U' R2",  # U-Perm (Ua)
            "R' F R' B2 R F' R' B2 R2",  # A-Perm (Aa)
            "R' U' F' R U R' U' R' F R2 U' R' U' R U R' U R",  # F-Perm
            "R' D' R U R' D R U'",  # Twisted TTLL commutator
            "F R U' R' U' R U R' F' D2 B L'",  # Multi-face scramble
        )
        self.assertGreaterEqual(len(algs), 20)
        for alg in algs:
            with self.subTest(alg=alg):
                rust_state = self.bridge.apply_alg(alg)
                py_state = Cube5c5e.solved().apply_alg(alg)
                self.assertEqual(rust_state.cp, py_state.cp)
                self.assertEqual(rust_state.co, py_state.co)
                self.assertEqual(rust_state.ep, py_state.ep)
                self.assertEqual(rust_state.eo, py_state.eo)

    def test_enumeration_counts_and_early_budget_pruning(self) -> None:
        ocll = _make_spec(
            "ocll",
            corner_perm="ignore",
            edge_perm="solved",
            dfr_perm="solved",
            piece_separation=(("UFR",), ("UFL",), ("UBL",), ("UBR",)),
        )
        ocll_res = self.bridge.enumerate_spec(ocll, hard_alg_budget=5000)
        self.assertEqual(ocll_res["step2_case_count"], 7)
        self.assertAlmostEqual(ocll_res["step2_skip_rate"], 1.0 / 27.0, places=9)

        ocll_pruned = self.bridge.enumerate_spec(ocll, hard_alg_budget=5)
        self.assertTrue(ocll_pruned["pruned"])

        pll = _make_spec("pll", corner_perm="any", edge_perm="any", dfr_perm="solved")
        pll_res = self.bridge.enumerate_spec(pll, hard_alg_budget=5000)
        self.assertEqual(pll_res["step2_case_count"], 21)
        self.assertAlmostEqual(pll_res["step2_skip_rate"], 4.0 / 288.0, places=9)

        ttll = _make_spec("ttll", corner_perm="any", edge_perm="any", dfr_perm="any")
        ttll_res = self.bridge.enumerate_spec(ttll, hard_alg_budget=220)
        self.assertEqual(ttll_res["step2_case_count"], 93)
        self.assertAlmostEqual(ttll_res["step2_skip_rate"], 4.0 / 1440.0, places=9)
        self.assertEqual(
            ttll_res["total_cases"],
            ttll_res["step1_case_count"] + ttll_res["step2_case_count"],
        )
        self.assertFalse(ttll_res["pruned"])

        ttll_pruned = self.bridge.enumerate_spec(ttll, hard_alg_budget=100)
        self.assertTrue(ttll_pruned["pruned"])

        pruned_method = MethodSpec(
            name="Pruned TTLL",
            intermediate=ttll,
            step1_alg_count=0,
            step2_alg_count=0,
            looks=2,
        )
        self.assertIsNone(
            self.bridge.solve_and_evaluate(pruned_method, hard_alg_budget=100)
        )

    def test_solve_and_evaluate_vanilla_vs_twisted_dfr(self) -> None:
        vanilla_spec = _make_spec(
            "vanilla_ttll",
            corner_perm="any",
            edge_perm="any",
            dfr_perm="any",
            dfr_offset=0,
            ufr_offset=0,
        )
        vanilla_method = MethodSpec(
            name="Vanilla TTLL",
            intermediate=vanilla_spec,
            step1_alg_count=0,
            step2_alg_count=0,
            looks=2,
        )
        vanilla_raw = self.bridge.solve_spec(
            vanilla_spec,
            hard_alg_budget=220,
            top_k=3,
            max_cases_per_step=5,
        )
        self.assertFalse(vanilla_raw["pruned"])
        self.assertEqual(len(vanilla_raw["step1_solved"]), 5)
        self.assertEqual(len(vanilla_raw["step2_solved"]), 5)
        for entry in vanilla_raw["step1_solved"] + vanilla_raw["step2_solved"]:
            self.assertGreater(len(entry["algs"]), 0)

        vanilla_report = self.bridge.solve_and_evaluate(
            vanilla_method,
            EvaluatorConfig(alg_budget=200),
            hard_alg_budget=220,
            top_k=3,
            max_cases_per_step=5,
        )
        self.assertIsInstance(vanilla_report, EvaluationReport)
        assert vanilla_report is not None
        self.assertEqual(vanilla_report.n_algs, vanilla_raw["step1_case_count"] + 93)
        self.assertGreater(vanilla_report.e_mcc_total, 0.0)
        self.assertGreater(vanilla_report.total_cost, 0.0)
        self.assertEqual(vanilla_report.rec_breakdowns[0].t_offset, 0.0)
        json.dumps(vanilla_report.to_dict())

        # Physically legal mod-3 twist sum: DFR=2 CCW, UFR=1 CW -> sum = 0 (mod 3).
        twisted_spec = _make_spec(
            "twisted_dfr_ttll",
            corner_perm="any",
            edge_perm="any",
            dfr_perm="any",
            dfr_offset=2,
            ufr_offset=1,
        )
        twisted_method = MethodSpec(
            name="Twisted DFR TTLL",
            intermediate=twisted_spec,
            step1_alg_count=0,
            step2_alg_count=0,
            looks=2,
        )
        twisted_report = self.bridge.solve_and_evaluate(
            twisted_method,
            EvaluatorConfig(alg_budget=200),
            hard_alg_budget=500,
            top_k=3,
            max_cases_per_step=5,
        )
        self.assertIsInstance(twisted_report, EvaluationReport)
        assert twisted_report is not None
        self.assertGreater(twisted_report.e_mcc_total, 0.0)
        self.assertGreater(twisted_report.rec_breakdowns[0].t_offset, 0.0)
        json.dumps(twisted_report.to_dict())

    def test_invalid_alg_raises_runtime_error(self) -> None:
        with self.assertRaises(RuntimeError):
            self.bridge.apply_alg("R Z9")


if __name__ == "__main__":
    unittest.main()
