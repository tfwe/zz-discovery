"""Tests for Milestone 6 coupled/slot-dual mutations, LLM bottleneck prompt, and stepping-stone archive."""

from __future__ import annotations

import json
import random
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from zz_discovery.archive import ArchiveConfig, ArchiveEntry, MapElitesArchive
from zz_discovery.discover import (
    DiscoveryConfig,
    _build_archive_config,
    _build_parser,
    default_seeds,
    run_discovery,
    seed_dfr_slot_dual,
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
from zz_discovery.spec import (
    ACTIVE_CORNERS,
    ACTIVE_EDGES,
    IntermediateStateSpec,
    PieceSpec,
)


def _make_report(
    name: str,
    n_algs: int,
    total_cost: float,
    *,
    skip_rate: float = 0.00278,
    bottlenecks: tuple[tuple[str, float], ...] = (("R U R' U' D R2 U' R", 19.25),),
) -> EvaluationReport:
    return EvaluationReport(
        method_name=name,
        e_mcc_steps=(total_cost * 0.45, total_cost * 0.45),
        e_mcc_total=total_cost * 0.9,
        look_cost=1.6,
        rec_breakdowns=(
            RecognitionBreakdown(
                v_blind=0.0,
                k_min=4,
                t_offset=0.25,
                total_score=1.1,
                collision_groups=0,
            ),
        ),
        rec_total=1.1,
        n_algs=n_algs,
        alg_penalty=0.0,
        total_cost=total_cost,
        skip_rate=skip_rate,
        bottlenecks=bottlenecks,
    )


def _make_phased_spec(sep: tuple[tuple[str, ...], ...] = (("UF", "UB"),)) -> IntermediateStateSpec:
    pieces: dict[str, PieceSpec] = {
        c: PieceSpec(piece=c, perm="any", orient_offset=0) for c in ACTIVE_CORNERS
    }
    for e in ACTIVE_EDGES:
        pieces[e] = PieceSpec(piece=e, perm="any", orient_offset=0)
    return IntermediateStateSpec(
        name="phased_stepping_stone",
        pieces=pieces,
        piece_separation=sep,
        step1_gens=("R", "U", "D", "F"),
        step2_gens=("R", "U", "D", "F"),
    )


def _make_twisted_multiset_spec() -> IntermediateStateSpec:
    pieces: dict[str, PieceSpec] = {
        c: PieceSpec(
            piece=c,
            perm="any",
            orient_offset=(2 if c == "DFR" else 0),
        )
        for c in ACTIVE_CORNERS
    }
    for e in ACTIVE_EDGES:
        pieces[e] = PieceSpec(
            piece=e,
            perm=("solved" if e == "FR" else "any"),
            orient_offset=0,
        )
    return IntermediateStateSpec(
        name="twisted_multiset_parent",
        pieces=pieces,
        corner_co_multiset=(1, 1, 1, 1),
        step1_gens=("R", "U", "D", "F"),
        step2_gens=("R", "U", "D", "F"),
    )


class TestM6CoupledAndSlotDualMutators(unittest.TestCase):
    def test_swap_slot_piece_fr_dfr_dual_and_pseudo_slot_solver_valid(self) -> None:
        bridge = SolverBridge()
        vanilla = seed_vanilla_zz_ct()
        dual = seed_dfr_slot_dual()
        wv = seed_wv_pll()

        saw_fr_to_dfr = False
        saw_dfr_to_fr = False
        saw_pseudo_slot = False

        # Verify FR -> DFR direct dual swap and pseudo-slot variants from vanilla.
        rng = random.Random(101)
        mut = EvolutionaryMutator(rng=rng)
        for gen in range(30):
            res = mut.mutate(vanilla, generation=gen, op_name="swap_slot_piece")
            self.assertEqual(res.op_name, "swap_slot_piece")
            self.assertNotEqual(
                canonical_spec_hash(res.spec), canonical_spec_hash(vanilla)
            )
            co_sum = sum(res.spec.pieces[c].orient_offset for c in ACTIVE_CORNERS) % 3
            self.assertEqual(co_sum, 0)
            enum = bridge.enumerate_spec(res.spec, hard_alg_budget=1000)
            self.assertFalse(enum["pruned"])

            dfr = res.spec.pieces["DFR"]
            fr = res.spec.pieces["FR"]
            if dfr.perm == "solved" and fr.perm == "any":
                self.assertEqual(dfr.orient_offset, 0)
                self.assertEqual(enum["step1_case_count"], 104)
                self.assertEqual(enum["step2_case_count"], 93)
                self.assertEqual(enum["total_cases"], 197)
                saw_fr_to_dfr = True
            elif dfr.perm == "subset" or fr.perm == "subset":
                target = dfr if dfr.perm == "subset" else fr
                self.assertTrue(target.subset)
                saw_pseudo_slot = True

        # Verify DFR -> FR direct dual swap from slot-dual seed.
        rng_dual = random.Random(202)
        mut_dual = EvolutionaryMutator(rng=rng_dual)
        for gen in range(20):
            res = mut_dual.mutate(dual, generation=gen, op_name="swap_slot_piece")
            fr = res.spec.pieces["FR"]
            dfr = res.spec.pieces["DFR"]
            if fr.perm == "solved" and dfr.perm == "any":
                enum = bridge.enumerate_spec(res.spec, hard_alg_budget=1000)
                self.assertEqual(enum["total_cases"], 197)
                saw_dfr_to_fr = True
                break

        # Also exercise swap_slot_piece on seed_wv_pll (both slots solved).
        res_wv = EvolutionaryMutator(rng=random.Random(7)).mutate(
            wv, generation=1, op_name="swap_slot_piece"
        )
        self.assertNotEqual(canonical_spec_hash(res_wv.spec), canonical_spec_hash(wv))
        bridge.enumerate_spec(res_wv.spec, hard_alg_budget=1000)

        self.assertTrue(saw_fr_to_dfr, "Expected direct FR -> DFR swap")
        self.assertTrue(saw_dfr_to_fr, "Expected direct DFR -> FR swap")
        self.assertTrue(saw_pseudo_slot, "Expected pseudo-slot subset variant")

    def test_coupled_phase_relax_co_parity_solved_in_smid_and_stepping_stones(self) -> None:
        bridge = SolverBridge()
        parents = [
            seed_vanilla_zz_ct(),
            seed_wv_pll(),
            _make_phased_spec((("UF", "UB"),)),
            _make_twisted_multiset_spec(),
        ]
        saw_360_from_vanilla = False
        saw_197_from_phased = False

        for parent in parents:
            mut = EvolutionaryMutator(rng=random.Random(303))
            for gen in range(25):
                res = mut.mutate(parent, generation=gen, op_name="coupled_phase_relax")
                self.assertEqual(res.op_name, "coupled_phase_relax")
                self.assertNotEqual(
                    canonical_spec_hash(res.spec), canonical_spec_hash(parent)
                )
                self.assertIsNone(res.spec.corner_co_multiset)
                self.assertEqual(res.spec.dfr_virtual_twist, 0)
                self.assertEqual(
                    sum(res.spec.pieces[c].orient_offset for c in ACTIVE_CORNERS) % 3,
                    0,
                )
                self.assertTrue(
                    all(res.spec.pieces[p].orient_offset == 0 for p in ACTIVE_CORNERS + ACTIVE_EDGES)
                )
                enum = bridge.enumerate_spec(res.spec, hard_alg_budget=1000)
                self.assertFalse(enum["pruned"])
                self.assertGreater(enum["step2_skip_rate"], 0.0)

                if parent.name == "seed_vanilla_zz_ct" and enum["total_cases"] == 360:
                    saw_360_from_vanilla = True
                if parent.name == "phased_stepping_stone" and enum["total_cases"] == 197:
                    saw_197_from_phased = True

        self.assertTrue(saw_360_from_vanilla, "Expected 360-alg stepping stone from vanilla")
        self.assertTrue(saw_197_from_phased, "Expected 197-alg return from phased stepping stone")

    def test_mutate_gens_balanced_step1_and_step2_with_rudl_and_rufl(self) -> None:
        bridge = SolverBridge()
        parent = seed_vanilla_zz_ct()
        mut = EvolutionaryMutator(rng=random.Random(404))
        s1_changed = 0
        s2_changed = 0
        s2_seen: set[tuple[str, ...]] = set()

        for gen in range(120):
            res = mut.mutate(parent, generation=gen, op_name="mutate_gens")
            if res.spec.step1_gens != parent.step1_gens:
                s1_changed += 1
            if res.spec.step2_gens != parent.step2_gens:
                s2_changed += 1
                s2_seen.add(res.spec.step2_gens)

        self.assertGreaterEqual(s1_changed, 35)
        self.assertGreaterEqual(s2_changed, 35)
        self.assertIn(("R", "U", "D", "L"), s2_seen)
        self.assertIn(("R", "U", "F", "L"), s2_seen)

        for gens in (("R", "U", "D", "L"), ("R", "U", "F", "L")):
            test_spec = IntermediateStateSpec(
                name=f"test_s2_{''.join(gens).lower()}",
                pieces=parent.pieces,
                step1_gens=parent.step1_gens,
                step2_gens=gens,
            )
            enum = bridge.enumerate_spec(test_spec, hard_alg_budget=300)
            self.assertFalse(enum["pruned"])
            self.assertEqual(enum["total_cases"], 197)

    def test_llm_mutator_prompt_includes_bottlenecks_n_algs_rec_and_backwards_compat(self) -> None:
        parent = seed_vanilla_zz_ct()
        report = _make_report(
            parent.name,
            197,
            28.05,
            bottlenecks=(
                ("R U R' U' D R2 U' R", 19.47),
                ("R' D' R U2 R' D R", 18.92),
            ),
        )
        captured_bodies: list[dict[str, object]] = []

        def _fake_urlopen(req: object, timeout: float = 30.0) -> MagicMock:
            data = json.loads(req.data.decode("utf-8"))  # type: ignore[attr-defined]
            captured_bodies.append(data)
            resp_payload = json.dumps(
                {"choices": [{"message": {"content": json.dumps(parent.to_dict())}}]}
            ).encode("utf-8")
            mock_resp = MagicMock()
            mock_resp.__enter__.return_value = mock_resp
            mock_resp.read.return_value = resp_payload
            return mock_resp

        llm = LLMBottleneckMutator("http://127.0.0.1:8000", "test-model")
        with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            res1 = llm.mutate(
                parent,
                report=report,
                generation=2,
                max_algs=220,
                stepping_stone_max_algs=360,
            )
            res2 = llm.mutate(parent, parent_report=report, generation=3)
            res3 = llm.mutate(parent, generation=4)

        self.assertEqual(res1.op_name, "llm_bottleneck")
        self.assertEqual(res2.op_name, "llm_bottleneck")
        self.assertEqual(res3.op_name, "llm_bottleneck")
        self.assertEqual(len(captured_bodies), 3)

        prompt1 = json.loads(captured_bodies[0]["messages"][1]["content"])  # type: ignore[index]
        self.assertEqual(prompt1["parent_n_algs"], 197)
        self.assertEqual(prompt1["target_budget"], 220)
        self.assertEqual(prompt1["stepping_stone_max_algs"], 360)
        self.assertEqual(len(prompt1["rec_breakdowns"]), 1)
        self.assertEqual(prompt1["rec_breakdowns"][0]["total_score"], 1.1)
        self.assertEqual(len(prompt1["top_bottlenecks"]), 2)
        self.assertEqual(prompt1["top_bottlenecks"][0]["alg"], "R U R' U' D R2 U' R")
        self.assertIn("coupled phasing", prompt1["task"].lower())
        self.assertIn("slot-dual", prompt1["task"].lower())

        prompt2 = json.loads(captured_bodies[1]["messages"][1]["content"])  # type: ignore[index]
        self.assertEqual(prompt2["parent_n_algs"], 197)
        self.assertEqual(len(prompt2["top_bottlenecks"]), 2)

        prompt3 = json.loads(captured_bodies[2]["messages"][1]["content"])  # type: ignore[index]
        self.assertIsNone(prompt3["parent_n_algs"])
        self.assertEqual(prompt3["top_bottlenecks"], [])


class TestM6SteppingStoneArchiveAndCli(unittest.TestCase):
    def test_stepping_stone_pruning_binning_and_budget_constrained_pareto(self) -> None:
        s_197 = seed_vanilla_zz_ct()
        s_260 = _make_phased_spec((("UF", "UB"),))

        def _fake_eval(
            spec: IntermediateStateSpec,
            config: EvaluatorConfig | None = None,
            *,
            hard_alg_budget: int = 220,
            **kwargs: object,
        ) -> SolveEvaluationResult:
            if spec.name == s_260.name:
                if hard_alg_budget < 260:
                    return SolveEvaluationResult(
                        report=None,
                        pruned=True,
                        step1_coverage=0.0,
                        step2_coverage=0.0,
                        min_coverage=0.0,
                        unsolved_cases=0,
                        elapsed_ms=1,
                        cache_hit=False,
                    )
                return SolveEvaluationResult(
                    report=_make_report(spec.name, 260, 25.0, skip_rate=0.00278),
                    pruned=False,
                    step1_coverage=1.0,
                    step2_coverage=1.0,
                    min_coverage=1.0,
                    unsolved_cases=0,
                    elapsed_ms=1,
                    cache_hit=False,
                    step1_skip_rate=0.001,
                    step2_skip_rate=0.00278,
                )
            return SolveEvaluationResult(
                report=_make_report(spec.name, 197, 28.0, skip_rate=0.00278),
                pruned=False,
                step1_coverage=1.0,
                step2_coverage=1.0,
                min_coverage=1.0,
                unsolved_cases=0,
                elapsed_ms=1,
                cache_hit=False,
                step1_skip_rate=0.0024,
                step2_skip_rate=0.00278,
            )

        bridge = SolverBridge()
        with patch.object(bridge, "evaluate_candidate", side_effect=_fake_eval):
            cfg_no_ss = DiscoveryConfig(
                generations=0,
                hard_alg_budget=220,
                stepping_stone_max_algs=None,
            )
            arch_no_ss, stats_no_ss = run_discovery(
                cfg_no_ss, bridge=bridge, seeds=[s_197, s_260]
            )
            self.assertEqual(stats_no_ss.pruned, 1)
            self.assertEqual(len(arch_no_ss), 1)
            self.assertNotIn(
                "### Budget-Constrained Pareto Frontier", arch_no_ss.summary_markdown()
            )

            with tempfile.TemporaryDirectory() as tmp:
                md_path = Path(tmp) / "report.md"
                cfg_ss = DiscoveryConfig(
                    generations=0,
                    hard_alg_budget=220,
                    stepping_stone_max_algs=360,
                    report_md_path=md_path,
                )
                arch_ss, stats_ss = run_discovery(
                    cfg_ss, bridge=bridge, seeds=[s_197, s_260]
                )
                self.assertEqual(stats_ss.pruned, 0)
                self.assertEqual(len(arch_ss), 2)
                cell_260 = arch_ss.bin_for(260, 0.00278)
                self.assertIsNotNone(cell_260)
                assert cell_260 is not None
                self.assertGreaterEqual(cell_260[0], 5)

                md = md_path.read_text(encoding="utf-8")
                self.assertIn("### Pareto Frontier", md)
                self.assertIn(
                    "### Budget-Constrained Pareto Frontier (<= 220 algs)", md
                )
                budget_section = md.split(
                    "### Budget-Constrained Pareto Frontier (<= 220 algs)"
                )[1]
                self.assertIn(s_197.name, budget_section)
                self.assertNotIn(s_260.name, budget_section)

        # Also verify archive bin edges extend cleanly.
        ac = _build_archive_config(
            DiscoveryConfig(hard_alg_budget=220, stepping_stone_max_algs=360)
        )
        self.assertEqual(ac.alg_bins[0], 0)
        self.assertEqual(ac.alg_bins[-1], 360)
        self.assertIn(220, ac.alg_bins)

    def test_seed_dfr_slot_dual_and_cli_flags(self) -> None:
        defaults = default_seeds()
        self.assertEqual(len(defaults), 3)
        self.assertNotIn("seed_dfr_slot_dual", [s.name for s in defaults])

        dual = seed_dfr_slot_dual()
        self.assertEqual(dual.pieces["DFR"].perm, "solved")
        self.assertEqual(dual.pieces["DFR"].orient_offset, 0)
        self.assertEqual(dual.pieces["FR"].perm, "any")

        bridge = SolverBridge()
        enum = bridge.enumerate_spec(dual, hard_alg_budget=220)
        self.assertFalse(enum["pruned"])
        self.assertEqual(enum["step1_case_count"], 104)
        self.assertEqual(enum["step2_case_count"], 93)
        self.assertEqual(enum["total_cases"], 197)

        parser = _build_parser()
        default_args = parser.parse_args([])
        self.assertIsNone(default_args.stepping_stone_max_algs)
        self.assertFalse(default_args.include_slot_dual_seed)

        custom_args = parser.parse_args(
            ["--stepping-stone-max-algs", "360", "--include-slot-dual-seed"]
        )
        self.assertEqual(custom_args.stepping_stone_max_algs, 360)
        self.assertTrue(custom_args.include_slot_dual_seed)

        seen_names: list[str] = []

        def _fake_eval(spec: IntermediateStateSpec, **kwargs: object) -> SolveEvaluationResult:
            seen_names.append(spec.name)
            return SolveEvaluationResult(
                report=_make_report(spec.name, 197, 28.0),
                pruned=False,
                step1_coverage=1.0,
                step2_coverage=1.0,
                min_coverage=1.0,
                unsolved_cases=0,
                elapsed_ms=1,
                cache_hit=False,
            )

        with patch.object(bridge, "evaluate_candidate", side_effect=_fake_eval):
            run_discovery(
                DiscoveryConfig(generations=0, include_slot_dual_seed=False),
                bridge=bridge,
            )
            self.assertNotIn("seed_dfr_slot_dual", seen_names)
            seen_names.clear()
            run_discovery(
                DiscoveryConfig(generations=0, include_slot_dual_seed=True),
                bridge=bridge,
            )
            self.assertIn("seed_dfr_slot_dual", seen_names)


if __name__ == "__main__":
    unittest.main()
