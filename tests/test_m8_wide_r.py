from __future__ import annotations

import unittest

from zz_discovery.discover import seed_twisted_zz_ct
from zz_discovery.mcc import score_alg_mcc
from zz_discovery.recognition import Cube5c5e, inverse_alg
from zz_discovery.solver_bridge import SolverBridge
from zz_discovery.spec import IntermediateStateSpec


class TestM8WideR(unittest.TestCase):
    def test_python_wide_r_apply_and_inverse(self) -> None:
        algs = [
            "r U R' U' r' F R F'",
            "r' U2 B' R2 B U2 r U' R U' R'",
            "R U' R D R' U' R r' U2 r D' R2",
            "F R' D2 r D' r' D2 R2 F' R'",
        ]
        for alg in algs:
            inv = inverse_alg(alg)
            end = Cube5c5e.solved().apply_alg(alg).apply_alg(inv)
            self.assertEqual(end, Cube5c5e.solved(), f"inverse failed for {alg}")
            self.assertGreater(score_alg_mcc(alg).total_cost, 0.0)

        with self.assertRaises(ValueError):
            Cube5c5e.solved().apply_alg("r U")

    def test_rust_python_parity_on_wide_r_algs(self) -> None:
        bridge = SolverBridge()
        algs = [
            "r U R' U' r' F R F'",
            "r' U2 B' R2 B U2 r U' R U' R'",
            "R U' R D R' U' R r' U2 r D' R2",
        ]
        for alg in algs:
            py_state = Cube5c5e.solved().apply_alg(alg)
            rs_state = bridge.apply_alg(alg)
            self.assertEqual(rs_state, py_state, f"parity mismatch for {alg}")

    def test_twisted_zz_ct_solves_with_wide_r_gens(self) -> None:
        bridge = SolverBridge()
        base = seed_twisted_zz_ct()
        spec = IntermediateStateSpec(
            name="twisted_zz_ct_wide_r_test",
            pieces=base.pieces,
            piece_separation=base.piece_separation,
            step1_gens=("R", "U", "D", "F"),
            step2_gens=("R", "U", "D", "r"),
            allowed_pre_adjust=base.allowed_pre_adjust,
            allowed_post_adjust=base.allowed_post_adjust,
            corner_co_multiset=base.corner_co_multiset,
            dfr_virtual_twist=base.dfr_virtual_twist,
            u_cp_solved=base.u_cp_solved,
        )
        res = bridge.solve_spec(spec, hard_alg_budget=250, max_cases_per_step=5)
        self.assertFalse(res["pruned"])
        self.assertEqual(len(res["step2_solved"]), 5)
        allowed_faces = {"R", "U", "D", "r"}
        for case in res["step2_solved"]:
            self.assertTrue(case["algs"], "expected at least one Step 2 alg")
            for alg in case["algs"]:
                for tok in alg.split():
                    self.assertIn(tok[0], allowed_faces)


if __name__ == "__main__":
    unittest.main()
