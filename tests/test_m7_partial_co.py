"""Tests for Milestone 7 partial-CO (`orient_offset=None`) and CP-first / 2GLL (`u_cp_solved`)."""

from __future__ import annotations

import hashlib
import json
import random
import unittest
from unittest.mock import patch

from zz_discovery.discover import (
    DiscoveryConfig,
    _build_parser,
    default_seeds,
    run_discovery,
    seed_partial_co_cp,
    seed_twisted_zz_ct,
    seed_vanilla_zz_ct,
    seed_wv_pll,
)
from zz_discovery.evaluator import EvaluationReport
from zz_discovery.mutator import EvolutionaryMutator, LLMBottleneckMutator
from zz_discovery.recognition import Cube5c5e, RecognitionBreakdown, RecognitionWeights, score_recognition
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


def _fake_report(name: str, n_algs: int = 200, total_cost: float = 28.0) -> EvaluationReport:
    return EvaluationReport(
        method_name=name,
        e_mcc_steps=(total_cost * 0.45, total_cost * 0.45),
        e_mcc_total=total_cost * 0.9,
        look_cost=1.6,
        rec_breakdowns=(
            RecognitionBreakdown(
                v_blind=0.0,
                k_min=4,
                t_offset=0.0,
                total_score=1.95,
                collision_groups=0,
            ),
        ),
        rec_total=1.95,
        n_algs=n_algs,
        alg_penalty=0.0,
        total_cost=total_cost,
        skip_rate=4.0 / 1296.0,
        bottlenecks=(("R U R' U'", 3.5),),
    )


class TestM7SpecSchema(unittest.TestCase):
    def test_orient_offset_none_round_trip_and_json_null(self) -> None:
        ps = PieceSpec(piece="UFR", perm="any", orient_offset=None)
        d = ps.to_dict()
        self.assertIn("orient_offset", d)
        self.assertIsNone(d["orient_offset"])
        raw = json.dumps(d)
        self.assertIn('"orient_offset": null', raw)
        reloaded = PieceSpec.from_dict(json.loads(raw))
        self.assertEqual(reloaded, ps)
        self.assertIsNone(reloaded.orient_offset)

    def test_legacy_default_zero_and_hash_backwards_compatibility(self) -> None:
        legacy_piece = PieceSpec.from_dict({"piece": "UFR", "perm": "any"})
        self.assertEqual(legacy_piece.orient_offset, 0)

        vanilla = seed_vanilla_zz_ct()
        d = vanilla.to_dict()
        self.assertNotIn("u_cp_solved", d)
        expected_hash = hashlib.sha256(
            json.dumps(d, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        self.assertEqual(canonical_spec_hash(vanilla), expected_hash)

        # Distinct deterministic hash when orient_offset=None or u_cp_solved=True.
        cp_seed = seed_partial_co_cp()
        self.assertTrue(cp_seed.to_dict().get("u_cp_solved"))
        self.assertNotEqual(canonical_spec_hash(cp_seed), expected_hash)

    def test_validation_rejects_bad_orient_offset_and_u_cp_solved(self) -> None:
        for bad in (True, False, -1, 3, "0", 1.5):
            with self.assertRaises(ValueError):
                PieceSpec(piece="UFR", perm="any", orient_offset=bad)  # type: ignore[arg-type]
        for bad in (True, False, -1, 2):
            with self.assertRaises(ValueError):
                PieceSpec(piece="UF", perm="any", orient_offset=bad)  # type: ignore[arg-type]

        vanilla = seed_vanilla_zz_ct()
        with self.assertRaises(ValueError):
            IntermediateStateSpec(
                name="bad_u_cp",
                pieces=vanilla.pieces,
                u_cp_solved=1,  # type: ignore[arg-type]
            )

    def test_non_zero_orient_offsets_ignores_none(self) -> None:
        cp_seed = seed_partial_co_cp()
        self.assertEqual(cp_seed.non_zero_orient_offsets(), 0)

        pieces = dict(cp_seed.pieces)
        pieces["DFR"] = PieceSpec(piece="DFR", perm="solved", orient_offset=2)
        pieces["FR"] = PieceSpec(piece="FR", perm="solved", orient_offset=1)
        spec = IntermediateStateSpec(
            name="mixed_offsets",
            pieces=pieces,
            u_cp_solved=True,
        )
        self.assertEqual(spec.non_zero_orient_offsets(), 2)

    def test_rejects_corner_co_multiset_with_null_u_corner(self) -> None:
        base = seed_vanilla_zz_ct()
        for u_corner in ("UFR", "UFL", "UBL", "UBR"):
            pieces = dict(base.pieces)
            pieces["DFR"] = PieceSpec(piece="DFR", perm="any", orient_offset=2)
            pieces[u_corner] = PieceSpec(piece=u_corner, perm="any", orient_offset=None)
            with self.assertRaises(ValueError):
                IntermediateStateSpec(
                    name=f"conflict_{u_corner}",
                    pieces=pieces,
                    corner_co_multiset=(0, 0, 0, 1),
                )


class TestM7Mutator(unittest.TestCase):
    def test_coupled_cp_co_swap_deterministic_valid_and_no_single_corner_noop(self) -> None:
        parents = [
            seed_vanilla_zz_ct(),
            seed_twisted_zz_ct(),
            seed_partial_co_cp(),
            seed_wv_pll(),
        ]
        saw_relaxed = False
        saw_restored = False

        for parent in parents:
            m1 = EvolutionaryMutator(rng=random.Random(707))
            m2 = EvolutionaryMutator(rng=random.Random(707))
            for gen in range(20):
                r1 = m1.mutate(parent, generation=gen, op_name="coupled_cp_co_swap")
                r2 = m2.mutate(parent, generation=gen, op_name="coupled_cp_co_swap")
                self.assertEqual(r1.spec.to_dict(), r2.spec.to_dict())
                self.assertEqual(r1.op_name, "coupled_cp_co_swap")
                self.assertNotEqual(
                    canonical_spec_hash(r1.spec), canonical_spec_hash(parent)
                )
                round_trip = IntermediateStateSpec.from_dict(r1.spec.to_dict())
                self.assertEqual(round_trip, r1.spec)

                none_corners = [
                    c for c in ACTIVE_CORNERS if r1.spec.pieces[c].orient_offset is None
                ]
                self.assertNotEqual(
                    len(none_corners),
                    1,
                    f"Single-corner CO relaxation is a no-op: {r1.spec}",
                )
                if len(none_corners) >= 2:
                    saw_relaxed = True
                if len(none_corners) == 0 and parent.name == "seed_partial_co_cp":
                    saw_restored = True

        self.assertTrue(saw_relaxed)
        self.assertTrue(saw_restored)

    def test_all_operators_handle_cp_first_parent_safely(self) -> None:
        cp_seed = seed_partial_co_cp()
        for op in EvolutionaryMutator.OPERATORS:
            with self.subTest(op=op):
                mut = EvolutionaryMutator(rng=random.Random(42))
                res = mut.mutate(cp_seed, generation=1, op_name=op)
                round_trip = IntermediateStateSpec.from_dict(res.spec.to_dict())
                self.assertEqual(round_trip, res.spec)

    def test_mutate_gens_supports_two_gen_and_keeps_eo_guard(self) -> None:
        cp_seed = seed_partial_co_cp()
        # Change step2_gens away from ("R", "U") to verify mutate_gens can emit ("R", "U").
        cp_rud = IntermediateStateSpec(
            name="cp_rud",
            pieces=cp_seed.pieces,
            step1_gens=cp_seed.step1_gens,
            step2_gens=("R", "U", "D"),
            u_cp_solved=True,
        )
        mut = EvolutionaryMutator(rng=random.Random(55))
        saw_ru = False
        for gen in range(80):
            res = mut.mutate(cp_rud, generation=gen, op_name="mutate_gens")
            if res.spec.step2_gens == ("R", "U"):
                saw_ru = True
                break
        self.assertTrue(saw_ru, "Expected mutate_gens to emit ('R', 'U') for CP-constrained spec")

        # When an edge is flipped, ("R", "U") must never be emitted.
        flipped_pieces = dict(cp_seed.pieces)
        flipped_pieces["UF"] = PieceSpec(piece="UF", perm="any", orient_offset=1)
        flipped_spec = IntermediateStateSpec(
            name="cp_flipped",
            pieces=flipped_pieces,
            step1_gens=("R", "U", "D", "F"),
            step2_gens=("R", "U", "D", "F"),
            u_cp_solved=True,
        )
        mut_f = EvolutionaryMutator(rng=random.Random(66))
        for gen in range(60):
            res = mut_f.mutate(flipped_spec, generation=gen, op_name="mutate_gens")
            self.assertTrue("F" in res.spec.step1_gens or "B" in res.spec.step1_gens)
            self.assertTrue("F" in res.spec.step2_gens or "B" in res.spec.step2_gens)
            self.assertNotEqual(res.spec.step2_gens, ("R", "U"))

    def test_llm_prompt_mentions_partial_co_and_cp_first(self) -> None:
        llm = LLMBottleneckMutator("http://127.0.0.1:8000", "test-model")
        payload = llm.build_prompt_payload(seed_partial_co_cp(), report=_fake_report("cp"))
        task_lower = payload["task"].lower()
        self.assertIn("orient_offset: null", task_lower)
        self.assertIn("partial-co", task_lower)
        self.assertIn("cp-first", task_lower)
        self.assertIn("u_cp_solved", task_lower)


class TestM7SeedCliAndSolver(unittest.TestCase):
    def test_seed_partial_co_cp_and_cli_flag(self) -> None:
        defaults = default_seeds()
        self.assertEqual(len(defaults), 3)
        self.assertNotIn("seed_partial_co_cp", [s.name for s in defaults])

        cp_seed = seed_partial_co_cp()
        self.assertTrue(cp_seed.u_cp_solved)
        self.assertEqual(cp_seed.pieces["DFR"].perm, "solved")
        self.assertEqual(cp_seed.pieces["DFR"].orient_offset, 0)
        self.assertEqual(cp_seed.pieces["FR"].perm, "solved")
        self.assertEqual(cp_seed.pieces["FR"].orient_offset, 0)
        for c in ("UFR", "UFL", "UBL", "UBR"):
            self.assertIsNone(cp_seed.pieces[c].orient_offset)
        for e in ACTIVE_EDGES:
            self.assertEqual(cp_seed.pieces[e].orient_offset, 0)
        self.assertEqual(cp_seed.step2_gens, ("R", "U"))

        parser = _build_parser()
        self.assertFalse(parser.parse_args([]).include_cp_first_seed)
        self.assertTrue(parser.parse_args(["--include-cp-first-seed"]).include_cp_first_seed)

        seen_names: list[str] = []

        def _fake_eval(spec: IntermediateStateSpec, **kwargs: object) -> SolveEvaluationResult:
            seen_names.append(spec.name)
            return SolveEvaluationResult(
                report=_fake_report(spec.name),
                pruned=False,
                step1_coverage=1.0,
                step2_coverage=1.0,
                min_coverage=1.0,
                unsolved_cases=0,
                elapsed_ms=1,
                cache_hit=False,
            )

        bridge = SolverBridge()
        with patch.object(bridge, "evaluate_candidate", side_effect=_fake_eval):
            run_discovery(
                DiscoveryConfig(generations=0, include_cp_first_seed=False),
                bridge=bridge,
            )
            self.assertNotIn("seed_partial_co_cp", seen_names)
            seen_names.clear()
            run_discovery(
                DiscoveryConfig(generations=0, include_cp_first_seed=True),
                bridge=bridge,
            )
            self.assertIn("seed_partial_co_cp", seen_names)

    def test_real_solver_enumerates_and_evaluates_seed_partial_co_cp(self) -> None:
        bridge = SolverBridge()
        cp_seed = seed_partial_co_cp()
        enum = bridge.enumerate_spec(cp_seed, hard_alg_budget=220)
        self.assertFalse(enum["pruned"])
        self.assertEqual(enum["step1_case_count"], 116)
        self.assertEqual(enum["step2_case_count"], 84)
        self.assertEqual(enum["total_cases"], 200)
        self.assertAlmostEqual(enum["step2_skip_rate"], 4.0 / 1296.0, places=9)

        res = bridge.evaluate_candidate(
            cp_seed,
            hard_alg_budget=220,
            max_cases_per_step=16,
        )
        self.assertFalse(res.pruned)
        self.assertEqual(res.min_coverage, 1.0)
        self.assertIsNotNone(res.report)
        assert res.report is not None
        self.assertEqual(res.report.n_algs, 200)


    def test_cp_through_co_recognition_penalty(self) -> None:
        w = RecognitionWeights()
        states = [Cube5c5e.solved(), Cube5c5e.case_state_for_alg("R U R' U'")]
        base = score_recognition(states, weights=w, cp_through_co=False)
        penalized = score_recognition(states, weights=w, cp_through_co=True)
        self.assertEqual(base.t_cp, 0.0)
        self.assertAlmostEqual(penalized.t_cp, w.w_cp_unoriented, places=9)
        self.assertAlmostEqual(
            penalized.total_score - base.total_score,
            w.w_cp_unoriented,
            places=9,
        )


if __name__ == "__main__":
    unittest.main()
