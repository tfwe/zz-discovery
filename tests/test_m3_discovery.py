"""Tests for Milestone 3 MAP-Elites archive, mutators, coverage guard, and discovery CLI."""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch
import urllib.error

import zz_discovery
from zz_discovery.archive import ArchiveConfig, ArchiveEntry, MapElitesArchive
from zz_discovery.discover import (
    DiscoveryConfig,
    run_discovery,
    seed_twisted_zz_ct,
    seed_vanilla_zz_ct,
    seed_wv_pll,
)
from zz_discovery.evaluator import EvaluationReport, EvaluatorConfig
from zz_discovery.mutator import EvolutionaryMutator, LLMBottleneckMutator
from zz_discovery.recognition import RecognitionBreakdown
from zz_discovery.solver_bridge import (
    SolveEvaluationResult,
    SolverBridge,
    canonical_spec_hash,
)
from zz_discovery.spec import ACTIVE_CORNERS, IntermediateStateSpec


def _fake_report(
    name: str,
    n_algs: int,
    total_cost: float,
    skip_rate: float = 0.0027,
) -> EvaluationReport:
    return EvaluationReport(
        method_name=name,
        e_mcc_steps=(total_cost * 0.5, total_cost * 0.5),
        e_mcc_total=total_cost,
        look_cost=1.6,
        rec_breakdowns=(
            RecognitionBreakdown(
                v_blind=0.0,
                k_min=4,
                t_offset=0.0,
                total_score=0.6,
                collision_groups=0,
            ),
        ),
        rec_total=0.6,
        n_algs=n_algs,
        alg_penalty=0.0,
        total_cost=total_cost,
        skip_rate=skip_rate,
        bottlenecks=(("R U R' U'", 3.5),),
    )


def _fake_entry(
    spec: IntermediateStateSpec,
    n_algs: int,
    total_cost: float,
    *,
    skip_rate: float = 0.0027,
    solve_coverage: float = 1.0,
    generation: int = 0,
    mutation_op: str = "seed",
) -> ArchiveEntry:
    return ArchiveEntry(
        spec=spec,
        spec_hash=canonical_spec_hash(spec),
        report=_fake_report(spec.name, n_algs, total_cost, skip_rate=skip_rate),
        generation=generation,
        parent_name=None,
        mutation_op=mutation_op,
        solve_coverage=solve_coverage,
        step1_skip_rate=0.0025,
        step2_skip_rate=skip_rate,
    )


class TestMapElitesArchive(unittest.TestCase):
    def test_binning_boundaries(self) -> None:
        arch = MapElitesArchive(ArchiveConfig())
        self.assertEqual(arch.bin_for(0, 0.0), (0, 0))
        self.assertEqual(arch.bin_for(49, 0.0019), (0, 0))
        self.assertEqual(arch.bin_for(50, 0.002), (1, 1))
        self.assertEqual(arch.bin_for(200, 0.02), (4, 4))
        self.assertEqual(arch.bin_for(220, 1.0), (4, 4))
        self.assertIsNone(arch.bin_for(-1, 0.0))
        self.assertIsNone(arch.bin_for(221, 0.0))
        self.assertIsNone(arch.bin_for(100, -0.01))
        self.assertIsNone(arch.bin_for(100, 1.01))

    def test_insert_coverage_guard_and_replacement(self) -> None:
        arch = MapElitesArchive(ArchiveConfig(min_required_coverage=1.0))
        spec = seed_vanilla_zz_ct()

        # Incomplete coverage MUST be rejected.
        self.assertFalse(arch.insert(_fake_entry(spec, 197, 10.0, solve_coverage=0.99)))
        self.assertEqual(len(arch), 0)

        # Out-of-budget alg count MUST be rejected.
        self.assertFalse(arch.insert(_fake_entry(spec, 221, 10.0, solve_coverage=1.0)))
        self.assertEqual(len(arch), 0)

        # Valid entry inserts; worse entry does not replace; better entry replaces.
        self.assertTrue(arch.insert(_fake_entry(spec, 197, 25.0, solve_coverage=1.0)))
        self.assertFalse(arch.insert(_fake_entry(spec, 197, 26.0, solve_coverage=1.0)))
        self.assertTrue(arch.insert(_fake_entry(spec, 197, 22.0, solve_coverage=1.0)))
        self.assertEqual(len(arch), 1)
        self.assertAlmostEqual(arch.elites()[0].report.total_cost, 22.0)

    def test_pareto_frontier_and_sampling(self) -> None:
        arch = MapElitesArchive()
        rng = random.Random(7)
        with self.assertRaises(ValueError):
            arch.sample_parent(rng)

        s_low = seed_wv_pll()
        s_mid = seed_vanilla_zz_ct()
        s_high = seed_twisted_zz_ct()

        # (40, 30.0) non-dominated, (120, 24.0) non-dominated, (180, 26.0) dominated by (120, 24.0),
        # (210, 20.0) non-dominated.
        self.assertTrue(arch.insert(_fake_entry(s_low, 40, 30.0, skip_rate=0.001)))
        self.assertTrue(arch.insert(_fake_entry(s_mid, 120, 24.0, skip_rate=0.003)))
        self.assertTrue(arch.insert(_fake_entry(s_mid, 180, 26.0, skip_rate=0.006)))
        self.assertTrue(arch.insert(_fake_entry(s_high, 210, 20.0, skip_rate=0.003)))

        elites = arch.elites()
        self.assertEqual([e.report.total_cost for e in elites], [20.0, 24.0, 26.0, 30.0])

        frontier = arch.pareto_frontier()
        self.assertEqual([e.report.n_algs for e in frontier], [40, 120, 210])

        rng_a = random.Random(123)
        rng_b = random.Random(123)
        picks_a = [arch.sample_parent(rng_a).report.n_algs for _ in range(10)]
        picks_b = [arch.sample_parent(rng_b).report.n_algs for _ in range(10)]
        self.assertEqual(picks_a, picks_b)

    def test_save_load_json_and_summary_markdown(self) -> None:
        arch = MapElitesArchive()
        spec = seed_vanilla_zz_ct()
        arch.insert(_fake_entry(spec, 197, 28.5, skip_rate=0.00278, generation=1, mutation_op="mutate_gens"))

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "archive.json"
            arch.save_json(path)
            loaded = MapElitesArchive.load_json(path)

        self.assertEqual(len(loaded), 1)
        e = loaded.elites()[0]
        self.assertEqual(e.spec.to_dict(), spec.to_dict())
        self.assertAlmostEqual(e.report.total_cost, 28.5)
        self.assertEqual(e.generation, 1)
        self.assertEqual(e.mutation_op, "mutate_gens")

        md = loaded.summary_markdown()
        self.assertIn("| Rank | Name | Algs | Skip | E[MCC] | Rec | J | Mutation | Gen |", md)
        self.assertIn("### Pareto Frontier", md)
        self.assertIn("seed_vanilla_zz_ct", md)


class TestMutators(unittest.TestCase):
    def test_all_six_evolutionary_operators_produce_valid_specs(self) -> None:
        parent = seed_vanilla_zz_ct()
        for op in EvolutionaryMutator.OPERATORS:
            with self.subTest(op=op):
                mutator = EvolutionaryMutator(rng=random.Random(42))
                res = mutator.mutate(parent, generation=3, op_name=op)
                self.assertEqual(res.op_name, op)
                self.assertTrue(res.spec.name.startswith(f"cand_g3_{op}_"))
                round_trip = IntermediateStateSpec.from_dict(res.spec.to_dict())
                self.assertEqual(round_trip, res.spec)
                if op == "twist_corner_offset":
                    if res.spec.corner_co_multiset is not None:
                        twist_sum = (
                            sum(res.spec.corner_co_multiset)
                            + res.spec.pieces["DFR"].orient_offset
                        ) % 3
                    else:
                        twist_sum = (
                            sum(res.spec.pieces[c].orient_offset for c in ACTIVE_CORNERS) % 3
                        )
                    self.assertEqual(twist_sum, 0)
                if op == "flip_edge_offset":
                    if any(res.spec.pieces[e].orient_offset == 1 for e in ("UF", "UL", "UB", "UR", "FR")):
                        self.assertTrue(
                            "F" in res.spec.step1_gens or "B" in res.spec.step1_gens
                        )

    def test_deterministic_seeding(self) -> None:
        parent = seed_vanilla_zz_ct()
        m1 = EvolutionaryMutator(rng=random.Random(99))
        m2 = EvolutionaryMutator(rng=random.Random(99))
        seq1 = [m1.mutate(parent, generation=i).spec.to_dict() for i in range(6)]
        seq2 = [m2.mutate(parent, generation=i).spec.to_dict() for i in range(6)]
        self.assertEqual(seq1, seq2)

    def test_llm_mutator_falls_back_on_errors(self) -> None:
        parent = seed_vanilla_zz_ct()
        report = _fake_report(parent.name, 197, 25.0)

        # Unreachable URL / URLError
        with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("down")):
            llm = LLMBottleneckMutator(
                "http://127.0.0.1:1/v1",
                "test-model",
                fallback=EvolutionaryMutator(rng=random.Random(5)),
            )
            res = llm.mutate(parent, report=report, generation=2)
            self.assertIn(res.op_name, EvolutionaryMutator.OPERATORS)

        # Invalid JSON response
        bad_resp = MagicMock()
        bad_resp.__enter__.return_value = io.BytesIO(b"not-json")
        bad_resp.read.return_value = b"not-json"
        with patch("urllib.request.urlopen", return_value=bad_resp):
            llm = LLMBottleneckMutator(
                "http://127.0.0.1:1",
                "test-model",
                fallback=EvolutionaryMutator(rng=random.Random(5)),
            )
            res = llm.mutate(parent, report=report, generation=2)
            self.assertIn(res.op_name, EvolutionaryMutator.OPERATORS)

        # Invalid schema JSON in choices
        bad_schema = json.dumps(
            {"choices": [{"message": {"content": '{"name": "bad", "pieces": {}}'}}]}
        ).encode("utf-8")
        schema_resp = MagicMock()
        schema_resp.__enter__.return_value = schema_resp
        schema_resp.read.return_value = bad_schema
        with patch("urllib.request.urlopen", return_value=schema_resp):
            llm = LLMBottleneckMutator(
                "http://127.0.0.1:1",
                "test-model",
                fallback=EvolutionaryMutator(rng=random.Random(5)),
            )
            res = llm.mutate(parent, report=report, generation=2)
            self.assertIn(res.op_name, EvolutionaryMutator.OPERATORS)

    def test_llm_mutator_parses_fenced_valid_spec(self) -> None:
        parent = seed_twisted_zz_ct()
        report = _fake_report(parent.name, 198, 24.0)
        fenced = "```json\n" + json.dumps(parent.to_dict()) + "\n```"
        body = json.dumps({"choices": [{"message": {"content": fenced}}]}).encode("utf-8")
        ok_resp = MagicMock()
        ok_resp.__enter__.return_value = ok_resp
        ok_resp.read.return_value = body
        with patch("urllib.request.urlopen", return_value=ok_resp):
            llm = LLMBottleneckMutator("http://localhost:8000", "local-llm")
            res = llm.mutate(parent, report=report, generation=4)
        self.assertEqual(res.op_name, "llm_bottleneck")
        self.assertTrue(res.spec.name.startswith("cand_g4_llm_bottleneck_"))


class TestSolverBridgeEvaluateCandidate(unittest.TestCase):
    def test_canonical_spec_hash_contract(self) -> None:
        spec = seed_vanilla_zz_ct()
        expected = hashlib.sha256(
            json.dumps(spec.to_dict(), sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        self.assertEqual(canonical_spec_hash(spec), expected)

    def test_pruned_skips_solve_and_caches_enum(self) -> None:
        spec = seed_vanilla_zz_ct()
        bridge = SolverBridge()
        enum_payload = {
            "step1_case_count": 104,
            "step2_case_count": 93,
            "total_cases": 197,
            "step1_skip_rate": 0.0024,
            "step2_skip_rate": 0.0027,
            "pruned": True,
            "elapsed_ms": 5,
        }
        with (
            patch.object(bridge, "enumerate_spec", return_value=enum_payload) as mock_enum,
            patch.object(bridge, "solve_spec") as mock_solve,
        ):
            r1 = bridge.evaluate_candidate(spec, hard_alg_budget=100)
            r2 = bridge.evaluate_candidate(spec, hard_alg_budget=100)

        self.assertTrue(r1.pruned)
        self.assertIsNone(r1.report)
        self.assertFalse(r1.cache_hit)
        self.assertTrue(r2.cache_hit)
        self.assertEqual(mock_enum.call_count, 1)
        mock_solve.assert_not_called()

    def test_coverage_guard_rejects_incomplete_solve(self) -> None:
        spec = seed_vanilla_zz_ct()
        bridge = SolverBridge()
        enum_payload = {
            "step1_case_count": 104,
            "step2_case_count": 93,
            "total_cases": 197,
            "step1_skip_rate": 0.0024,
            "step2_skip_rate": 0.0027,
            "pruned": False,
        }
        solve_payload = {
            "pruned": False,
            "step1_case_count": 104,
            "step2_case_count": 93,
            "step1_skip_rate": 0.0024,
            "step2_skip_rate": 0.0027,
            "step1_solved": [
                {"cp": [0, 1, 2, 3, 4], "co": [0] * 5, "ep": [0, 1, 2, 3, 4], "eo": [0] * 5, "multiplicity": 1, "algs": ["R U R'"]},
            ],
            "step2_solved": [
                {"cp": [0, 1, 2, 3, 4], "co": [0] * 5, "ep": [0, 1, 2, 3, 4], "eo": [0] * 5, "multiplicity": 1, "algs": ["R U R'"]},
                {"cp": [0, 1, 2, 3, 4], "co": [0] * 5, "ep": [0, 1, 2, 3, 4], "eo": [0] * 5, "multiplicity": 1, "algs": []},
            ],
        }
        with (
            patch.object(bridge, "enumerate_spec", return_value=enum_payload),
            patch.object(bridge, "solve_spec", return_value=solve_payload) as mock_solve,
        ):
            r1 = bridge.evaluate_candidate(spec, max_cases_per_step=2, min_required_coverage=1.0)
            r2 = bridge.evaluate_candidate(spec, max_cases_per_step=2, min_required_coverage=1.0)

        self.assertIsInstance(r1, SolveEvaluationResult)
        self.assertFalse(r1.pruned)
        self.assertIsNone(r1.report)
        self.assertEqual(r1.step1_coverage, 1.0)
        self.assertEqual(r1.step2_coverage, 0.5)
        self.assertEqual(r1.min_coverage, 0.5)
        self.assertEqual(r1.unsolved_cases, 1)
        self.assertFalse(r1.cache_hit)
        self.assertTrue(r2.cache_hit)
        self.assertEqual(mock_solve.call_count, 1)


class TestDiscoveryEndToEnd(unittest.TestCase):
    def test_lazy_package_reexports(self) -> None:
        self.assertIs(zz_discovery.MapElitesArchive, MapElitesArchive)
        self.assertIs(zz_discovery.EvolutionaryMutator, EvolutionaryMutator)
        self.assertIs(zz_discovery.LLMBottleneckMutator, LLMBottleneckMutator)
        self.assertIs(zz_discovery.DiscoveryConfig, DiscoveryConfig)
        self.assertIs(zz_discovery.run_discovery, run_discovery)

    def test_cli_help_has_no_runpy_warning(self) -> None:
        proc = subprocess.run(
            [sys.executable, "-m", "zz_discovery.discover", "--help"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertNotIn("RuntimeWarning", proc.stderr)
        self.assertIn("--generations", proc.stdout)

    def test_end_to_end_smoke_discovery_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ckpt = Path(tmp) / "ckpt.json"
            report_md = Path(tmp) / "report.md"
            cfg = DiscoveryConfig(
                generations=2,
                batch_size=3,
                hard_alg_budget=220,
                top_k=3,
                max_cases_per_step=8,
                min_required_coverage=1.0,
                seed=42,
                checkpoint_path=ckpt,
                report_md_path=report_md,
            )
            archive, stats = run_discovery(cfg, eval_config=EvaluatorConfig())
            self.assertGreaterEqual(stats.evaluated, 9)
            self.assertGreaterEqual(stats.inserted, 1)
            self.assertGreaterEqual(len(archive), 1)
            self.assertGreaterEqual(len(archive.pareto_frontier()), 1)
            self.assertTrue(ckpt.is_file())
            self.assertTrue(report_md.is_file())

            reloaded = MapElitesArchive.load_json(ckpt)
            self.assertEqual(len(reloaded), len(archive))
            md = report_md.read_text(encoding="utf-8")
            self.assertIn("### Pareto Frontier", md)


if __name__ == "__main__":
    unittest.main()
