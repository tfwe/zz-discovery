from __future__ import annotations

import json
import unittest

from zz_discovery.evaluator import (
    EvaluationReport,
    EvaluatorConfig,
    StepInput,
    evaluate_method,
)
from zz_discovery.mcc import (
    MCCWeights,
    expected_mcc,
    parse_alg,
    score_alg_mcc,
)
from zz_discovery.recognition import (
    Cube5c5e,
    RecognitionWeights,
    case_state_for_alg,
    inverse_alg,
    score_recognition,
)
from zz_discovery.spec import (
    ACTIVE_CORNERS,
    ACTIVE_EDGES,
    IntermediateStateSpec,
    MethodSpec,
    PieceSpec,
)


def _make_vanilla_pieces() -> dict[str, PieceSpec]:
    """Return a valid 10-piece mapping with solved/0-offset specs."""
    pieces: dict[str, PieceSpec] = {}
    for corner in ACTIVE_CORNERS:
        pieces[corner] = PieceSpec(piece=corner, perm="solved", orient_offset=0)
    for edge in ACTIVE_EDGES:
        pieces[edge] = PieceSpec(piece=edge, perm="solved", orient_offset=0)
    return pieces


class TestSpec(unittest.TestCase):
    """Tests for zz_discovery.spec dataclasses and validation."""

    def test_valid_piece_specs(self) -> None:
        corner = PieceSpec(piece="UFR", perm="any", orient_offset=2)
        edge = PieceSpec(piece="UF", perm="solved", orient_offset=1)
        subset_corner = PieceSpec(
            piece="UFL",
            perm="subset",
            orient_offset=0,
            subset=("UFL", "UBL"),
        )
        subset_edge = PieceSpec(
            piece="FR",
            perm="subset",
            orient_offset=1,
            subset=("UF", "FR"),
        )
        self.assertEqual(corner.piece, "UFR")
        self.assertEqual(edge.orient_offset, 1)
        self.assertEqual(subset_corner.subset, ("UFL", "UBL"))
        self.assertEqual(subset_edge.perm, "subset")

    def test_invalid_piece_specs_raise_value_error(self) -> None:
        with self.assertRaises(ValueError):
            PieceSpec(piece="DFL")  # unknown active piece

        with self.assertRaises(ValueError):
            PieceSpec(piece="UFR", perm="fixed")  # invalid perm mode

        for bad_corner_orient in (-1, 3, True, False):
            with self.subTest(bad_corner_orient=bad_corner_orient):
                with self.assertRaises(ValueError):
                    PieceSpec(piece="UFR", orient_offset=bad_corner_orient)  # type: ignore[arg-type]

        for bad_edge_orient in (-1, 2, True, False):
            with self.subTest(bad_edge_orient=bad_edge_orient):
                with self.assertRaises(ValueError):
                    PieceSpec(piece="UF", orient_offset=bad_edge_orient)  # type: ignore[arg-type]

        with self.assertRaises(ValueError):
            PieceSpec(piece="UFR", perm="subset", subset=())

        with self.assertRaises(ValueError):
            PieceSpec(piece="UFR", perm="subset", subset=("UF",))

        with self.assertRaises(ValueError):
            PieceSpec(piece="UF", perm="subset", subset=("UFR",))

    def test_intermediate_state_spec_validation(self) -> None:
        valid = IntermediateStateSpec(
            name="Vanilla",
            pieces=_make_vanilla_pieces(),
            piece_separation=(("UFR", "DFR"), ("UF", "FR")),
        )
        self.assertEqual(valid.name, "Vanilla")

        # Missing active piece
        missing = _make_vanilla_pieces()
        missing.pop("DFR")
        with self.assertRaises(ValueError):
            IntermediateStateSpec(name="Missing", pieces=missing)

        # Extra unknown piece
        extra = _make_vanilla_pieces()
        extra["DFL"] = PieceSpec(piece="UFR")
        with self.assertRaises(ValueError):
            IntermediateStateSpec(name="Extra", pieces=extra)

        # Mismatched key vs PieceSpec.piece
        mismatched = _make_vanilla_pieces()
        mismatched["UFR"] = PieceSpec(piece="UFL")
        with self.assertRaises(ValueError):
            IntermediateStateSpec(name="Mismatch", pieces=mismatched)

        # Blank name
        for blank in ("", "   "):
            with self.subTest(blank=blank):
                with self.assertRaises(ValueError):
                    IntermediateStateSpec(name=blank, pieces=_make_vanilla_pieces())

        # Invalid piece in piece_separation
        with self.assertRaises(ValueError):
            IntermediateStateSpec(
                name="BadSep",
                pieces=_make_vanilla_pieces(),
                piece_separation=(("UFR", "DBL"),),
            )

    def test_non_zero_orient_offsets(self) -> None:
        vanilla = IntermediateStateSpec(name="Vanilla", pieces=_make_vanilla_pieces())
        self.assertEqual(vanilla.non_zero_orient_offsets(), 0)

        twisted_pieces = _make_vanilla_pieces()
        twisted_pieces["DFR"] = PieceSpec(piece="DFR", perm="solved", orient_offset=2)
        twisted = IntermediateStateSpec(name="TwistedDFR", pieces=twisted_pieces)
        self.assertEqual(twisted.non_zero_orient_offsets(), 1)

    def test_method_spec_counts_and_validation(self) -> None:
        intermediate = IntermediateStateSpec(name="LL", pieces=_make_vanilla_pieces())
        method = MethodSpec(
            name="TestMethod",
            intermediate=intermediate,
            step1_alg_count=27,
            step2_alg_count=21,
            looks=2,
            skip_rate=0.05,
            notes="2-look baseline",
        )
        self.assertEqual(method.total_algs, 48)

        with self.assertRaises(ValueError):
            MethodSpec(
                name="NegStep1",
                intermediate=None,
                step1_alg_count=-1,
                step2_alg_count=10,
            )

        with self.assertRaises(ValueError):
            MethodSpec(
                name="NegStep2",
                intermediate=None,
                step1_alg_count=10,
                step2_alg_count=-1,
            )

        with self.assertRaises(ValueError):
            MethodSpec(
                name="ZeroLooks",
                intermediate=None,
                step1_alg_count=10,
                step2_alg_count=10,
                looks=0,
            )

        for bad_skip in (-0.01, 1.01, True):
            with self.subTest(bad_skip=bad_skip):
                with self.assertRaises(ValueError):
                    MethodSpec(
                        name="BadSkip",
                        intermediate=None,
                        step1_alg_count=10,
                        step2_alg_count=10,
                        skip_rate=bad_skip,  # type: ignore[arg-type]
                    )

    def test_json_round_trip(self) -> None:
        piece = PieceSpec(
            piece="UFR",
            perm="subset",
            orient_offset=2,
            subset=("UFR", "DFR"),
        )
        piece_rt = PieceSpec.from_dict(json.loads(json.dumps(piece.to_dict())))
        self.assertEqual(piece_rt, piece)

        pieces = _make_vanilla_pieces()
        pieces["UFR"] = piece
        intermediate = IntermediateStateSpec(
            name="CustomInt",
            pieces=pieces,
            piece_separation=(("UFR", "DFR"), ("UF", "UR")),
            step1_gens=("R", "U", "F"),
            step2_gens=("R", "U"),
            allowed_pre_adjust=("", "U"),
            allowed_post_adjust=("", "U", "U'"),
        )
        intermediate_rt = IntermediateStateSpec.from_dict(
            json.loads(json.dumps(intermediate.to_dict()))
        )
        self.assertEqual(intermediate_rt, intermediate)

        method_with_int = MethodSpec(
            name="WithInt",
            intermediate=intermediate,
            step1_alg_count=42,
            step2_alg_count=21,
            looks=2,
            skip_rate=0.125,
            notes="round trip",
        )
        method_with_int_rt = MethodSpec.from_dict(
            json.loads(json.dumps(method_with_int.to_dict()))
        )
        self.assertEqual(method_with_int_rt, method_with_int)

        method_no_int = MethodSpec(
            name="NoInt",
            intermediate=None,
            step1_alg_count=493,
            step2_alg_count=0,
            looks=1,
            skip_rate=0.0,
        )
        method_no_int_rt = MethodSpec.from_dict(
            json.loads(json.dumps(method_no_int.to_dict()))
        )
        self.assertEqual(method_no_int_rt, method_no_int)


class TestMCC(unittest.TestCase):
    """Tests for zz_discovery.mcc algorithm parsing and ergonomic scoring."""

    def test_parse_alg_valid_and_blank(self) -> None:
        self.assertEqual(parse_alg(""), [])
        self.assertEqual(parse_alg("   \t\n  "), [])

        valid_tokens = [
            "R", "R'", "R2",
            "U", "U'", "U2",
            "F", "F'", "F2",
            "D", "D'", "D2",
            "L", "L'", "L2",
            "B", "B'", "B2",
            "r", "r'", "r2",
            "u", "u'", "u2",
            "M", "M'", "M2",
            "S", "S'", "S2",
            "x", "x'", "x2",
            "y", "y'", "y2",
            "z", "z'", "z2",
        ]
        self.assertEqual(parse_alg("  ".join(valid_tokens)), valid_tokens)

    def test_parse_alg_invalid_raises(self) -> None:
        for bad_alg in ("X", "R3", "U'2", "foo", "R U X", "F2'"):
            with self.subTest(bad_alg=bad_alg):
                with self.assertRaises(ValueError):
                    parse_alg(bad_alg)

    def test_sune_ergonomics_beats_bl_heavy(self) -> None:
        sune = score_alg_mcc("R U R' U R U2 R'")
        bl_heavy = score_alg_mcc("B L B' L B L2 B'")
        self.assertEqual(len(sune.moves), len(bl_heavy.moves))
        self.assertLess(sune.total_cost, bl_heavy.total_cost)

    def test_rotation_penalty_and_count(self) -> None:
        weights = MCCWeights()
        no_rot = score_alg_mcc("R U R'", weights=weights)
        with_rot = score_alg_mcc("y R U R'", weights=weights)
        self.assertEqual(no_rot.rotations, 0)
        self.assertEqual(with_rot.rotations, 1)
        self.assertAlmostEqual(
            with_rot.total_cost - no_rot.total_cost,
            weights.rotation_penalty,
            places=9,
        )

    def test_regrip_penalty_and_count(self) -> None:
        base_weights = MCCWeights()
        no_regrip_weights = MCCWeights(regrip_penalty=0.0)

        for alg in ("B", "R R", "B U B'"):
            with self.subTest(alg=alg):
                bd = score_alg_mcc(alg, weights=base_weights)
                bd_zero = score_alg_mcc(alg, weights=no_regrip_weights)
                self.assertGreaterEqual(bd.regrips, 1)
                self.assertAlmostEqual(
                    bd.total_cost - bd_zero.total_cost,
                    bd.regrips * base_weights.regrip_penalty,
                    places=9,
                )

    def test_overwork_penalty_and_count(self) -> None:
        weights = MCCWeights()
        no_overwork_weights = MCCWeights(overwork_penalty=0.0)

        separated = score_alg_mcc("U R U", weights=weights)
        consecutive = score_alg_mcc("U U", weights=weights)
        consecutive_no_pen = score_alg_mcc("U U", weights=no_overwork_weights)

        self.assertEqual(separated.overwork_count, 0)
        self.assertGreaterEqual(consecutive.overwork_count, 1)
        self.assertAlmostEqual(
            consecutive.total_cost - consecutive_no_pen.total_cost,
            consecutive.overwork_count * weights.overwork_penalty,
            places=9,
        )

    def test_expected_mcc_normalization_and_validation(self) -> None:
        algs = [("R U R'", 1.0), ("R U R' U R U2 R'", 3.0)]
        scaled = [(alg, prob * 10.0) for alg, prob in algs]
        self.assertAlmostEqual(expected_mcc(algs), expected_mcc(scaled), places=9)

        with self.assertRaises(ValueError):
            expected_mcc([])

        with self.assertRaises(ValueError):
            expected_mcc([("R U R'", -0.1), ("U", 1.0)])

        with self.assertRaises(ValueError):
            expected_mcc([("R U R'", 0.0), ("U", 0.0)])


class TestRecognition(unittest.TestCase):
    """Tests for zz_discovery.recognition cube group and UFR recognition model."""

    def test_order_4_axiom_all_faces(self) -> None:
        solved = Cube5c5e.solved()
        for face in ("R", "U", "F", "D", "L", "B"):
            with self.subTest(face=face):
                twice = solved.apply_alg(f"{face} {face}")
                four_times = solved.apply_alg(f"{face} {face} {face} {face}")
                self.assertNotEqual(twice, solved)
                self.assertEqual(four_times, solved)

    def test_inverse_axiom_and_case_state(self) -> None:
        solved = Cube5c5e.solved()
        scramble = "R U F' L2 D B' R' U2 F"
        scrambled = solved.apply_alg(scramble)
        self.assertNotEqual(scrambled, solved)
        self.assertEqual(scrambled.apply_alg(inverse_alg(scramble)), solved)

        case_state = case_state_for_alg(scramble)
        self.assertEqual(case_state.apply_alg(scramble), solved)

    def test_sexy_move_order_6(self) -> None:
        solved = Cube5c5e.solved()
        sexy = "R U R' U'"
        self.assertNotEqual(solved.apply_alg(sexy), solved)
        self.assertEqual(solved.apply_alg(" ".join([sexy] * 6)), solved)

    def test_t_perm_order_2(self) -> None:
        solved = Cube5c5e.solved()
        t_perm = "R U R' U' R' F R2 U' R' U' R U R' F'"
        after_one = solved.apply_alg(t_perm)
        after_two = after_one.apply_alg(t_perm)
        self.assertNotEqual(after_one, solved)
        self.assertEqual(after_two, solved)

    def test_visible_ufr_signature_length_18(self) -> None:
        sig = Cube5c5e.solved().visible_ufr_signature()
        self.assertEqual(len(sig), 18)

    def test_two_sided_ufr_collision_ul_ub_swap(self) -> None:
        solved = Cube5c5e.solved()
        swapped_ul_ub = Cube5c5e(
            cp=(0, 1, 2, 3, 4),
            co=(0, 0, 0, 0, 0),
            ep=(0, 2, 1, 3, 4),
            eo=(0, 0, 0, 0, 0),
        )
        self.assertNotEqual(swapped_ul_ub, solved)
        self.assertEqual(
            swapped_ul_ub.visible_ufr_signature(),
            solved.visible_ufr_signature(),
        )
        bd = score_recognition([solved, swapped_ul_ub])
        self.assertEqual(bd.v_blind, 1.0)
        self.assertEqual(bd.collision_groups, 1)

    def test_k_min_edge_and_distinguishing_cases(self) -> None:
        solved = Cube5c5e.solved()
        self.assertEqual(score_recognition([]).k_min, 0)
        self.assertEqual(score_recognition([solved]).k_min, 0)

        # Two states differing on visible stickers need exactly 1 sticker to separate
        twisted_ufr = Cube5c5e(
            cp=(0, 1, 2, 3, 4),
            co=(1, 0, 0, 0, 0),
            ep=(0, 1, 2, 3, 4),
            eo=(0, 0, 0, 0, 0),
        )
        bd_two = score_recognition([solved, twisted_ufr])
        self.assertEqual(bd_two.k_min, 1)

        # Multiple distinct visible signatures require >= 1 distinguishing stickers
        states = [
            solved,
            solved.apply_move("U"),
            solved.apply_move("R"),
            solved.apply_move("F"),
        ]
        bd_multi = score_recognition(states)
        self.assertGreaterEqual(bd_multi.k_min, 1)

    def test_t_offset_linearity_and_negative_raises(self) -> None:
        solved = Cube5c5e.solved()
        weights = RecognitionWeights(w_blind=2.0, w_kmin=0.15, w_offset=0.45)

        bd0 = score_recognition([solved], non_zero_offsets=0, weights=weights)
        bd1 = score_recognition([solved], non_zero_offsets=1, weights=weights)
        bd3 = score_recognition([solved], non_zero_offsets=3, weights=weights)

        self.assertAlmostEqual(bd0.t_offset, 0.0, places=9)
        self.assertAlmostEqual(bd1.t_offset, weights.w_offset, places=9)
        self.assertAlmostEqual(bd3.t_offset, 3 * weights.w_offset, places=9)

        with self.assertRaises(ValueError):
            score_recognition([solved], non_zero_offsets=-1, weights=weights)


class TestEvaluator(unittest.TestCase):
    """Tests for zz_discovery.evaluator method scoring and reporting."""

    def test_exact_j_formula(self) -> None:
        spec = MethodSpec(
            name="TwoStep",
            intermediate=None,
            step1_alg_count=30,
            step2_alg_count=20,
            looks=2,
            skip_rate=0.1,
        )
        steps = [
            StepInput(
                name="Step1",
                weighted_algs=(("R U R'", 0.4), ("R U2 R'", 0.6)),
                alg_count=30,
                non_zero_offsets=1,
            ),
            StepInput(
                name="Step2",
                weighted_algs=(("R U R' U R U2 R'", 0.5), ("U", 0.5)),
                alg_count=20,
                non_zero_offsets=0,
            ),
        ]
        cfg = EvaluatorConfig(
            c_look=1.6,
            lambda_rec=1.25,
            lambda_alg=0.05,
            alg_budget=40,
        )
        report = evaluate_method(spec, steps, config=cfg)

        exp_mcc_1 = expected_mcc(steps[0].weighted_algs, weights=cfg.mcc_weights)
        exp_mcc_2 = expected_mcc(steps[1].weighted_algs, weights=cfg.mcc_weights)
        exp_rec_1 = score_recognition(
            [case_state_for_alg(a) for a, _ in steps[0].weighted_algs],
            non_zero_offsets=1,
            weights=cfg.rec_weights,
        )
        exp_rec_2 = score_recognition(
            [case_state_for_alg(a) for a, _ in steps[1].weighted_algs],
            non_zero_offsets=0,
            weights=cfg.rec_weights,
        )

        expected_look_cost = cfg.c_look * max(0, spec.looks - 1)
        expected_rec_total = exp_rec_1.total_score + exp_rec_2.total_score
        expected_alg_penalty = cfg.lambda_alg * max(0, spec.total_algs - cfg.alg_budget)
        expected_total = (
            (exp_mcc_1 + exp_mcc_2)
            + expected_look_cost
            + cfg.lambda_rec * expected_rec_total
            + expected_alg_penalty
        )

        self.assertAlmostEqual(report.e_mcc_steps[0], exp_mcc_1, places=9)
        self.assertAlmostEqual(report.e_mcc_steps[1], exp_mcc_2, places=9)
        self.assertAlmostEqual(report.e_mcc_total, exp_mcc_1 + exp_mcc_2, places=9)
        self.assertAlmostEqual(report.look_cost, expected_look_cost, places=9)
        self.assertAlmostEqual(report.rec_total, expected_rec_total, places=9)
        self.assertEqual(report.n_algs, 50)
        self.assertAlmostEqual(report.alg_penalty, expected_alg_penalty, places=9)
        self.assertAlmostEqual(report.total_cost, expected_total, places=9)
        self.assertAlmostEqual(report.skip_rate, 0.1, places=9)

    def test_alg_budget_boundary_and_penalty(self) -> None:
        steps = [
            StepInput(
                name="OnlyStep",
                weighted_algs=(("R U R'", 1.0),),
                alg_count=50,
            )
        ]
        cfg = EvaluatorConfig(lambda_alg=0.05, alg_budget=100)

        within_budget = MethodSpec(
            name="Within",
            intermediate=None,
            step1_alg_count=100,
            step2_alg_count=0,
            looks=1,
        )
        rep_within = evaluate_method(within_budget, steps, config=cfg)
        self.assertEqual(rep_within.alg_penalty, 0.0)

        over_budget = MethodSpec(
            name="Over",
            intermediate=None,
            step1_alg_count=80,
            step2_alg_count=45,
            looks=1,
        )
        rep_over = evaluate_method(over_budget, steps, config=cfg)
        self.assertAlmostEqual(rep_over.alg_penalty, 0.05 * 25, places=9)

    def test_bottlenecks_unique_top5_descending(self) -> None:
        algs_step1 = (
            ("U", 0.2),
            ("R U", 0.2),
            ("R U R'", 0.2),
            ("R U R' U", 0.2),
            ("R U R' U R", 0.2),
        )
        # Include duplicate "R U R'" plus 2 heavier algs for 7 unique algs total
        algs_step2 = (
            ("R U R'", 0.25),
            ("R U R' U R U2 R'", 0.25),
            ("B L B' L B L2 B'", 0.5),
        )
        spec = MethodSpec(
            name="BottleneckTest",
            intermediate=None,
            step1_alg_count=5,
            step2_alg_count=3,
            looks=2,
        )
        steps = [
            StepInput(name="S1", weighted_algs=algs_step1, alg_count=5),
            StepInput(name="S2", weighted_algs=algs_step2, alg_count=3),
        ]
        report = evaluate_method(spec, steps)

        self.assertEqual(len(report.bottlenecks), 5)
        bottleneck_algs = [alg for alg, _ in report.bottlenecks]
        bottleneck_costs = [cost for _, cost in report.bottlenecks]
        self.assertEqual(len(set(bottleneck_algs)), 5)
        for i in range(len(bottleneck_costs) - 1):
            self.assertGreater(bottleneck_costs[i], bottleneck_costs[i + 1])

    def test_evaluation_report_to_dict_json_serializable(self) -> None:
        spec = MethodSpec(
            name="JsonCheck",
            intermediate=None,
            step1_alg_count=12,
            step2_alg_count=8,
            looks=2,
            skip_rate=0.05,
        )
        steps = [
            StepInput(
                name="S1",
                weighted_algs=(("R U R'", 0.5), ("R U2 R'", 0.5)),
                alg_count=12,
            ),
            StepInput(
                name="S2",
                weighted_algs=(("R U R' U R U2 R'", 1.0),),
                alg_count=8,
            ),
        ]
        report = evaluate_method(spec, steps)
        self.assertIsInstance(report, EvaluationReport)
        payload = json.loads(json.dumps(report.to_dict()))
        self.assertEqual(payload["method_name"], "JsonCheck")
        self.assertEqual(payload["n_algs"], 20)
        self.assertEqual(len(payload["rec_breakdowns"]), 2)
        self.assertIsInstance(payload["bottlenecks"], list)


if __name__ == "__main__":
    unittest.main()
