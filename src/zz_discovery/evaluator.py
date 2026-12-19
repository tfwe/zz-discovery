"""Method-level evaluation combining MCC execution cost, look count, recognition, and alg budget."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from .mcc import MCCWeights, expected_mcc, score_alg_mcc
from .recognition import (
    Cube5c5e,
    RecognitionBreakdown,
    RecognitionWeights,
    case_state_for_alg,
    score_recognition,
)
from .spec import MethodSpec


@dataclass(frozen=True)
class EvaluatorConfig:
    """Configuration weights and budget parameters for method evaluation."""

    c_look: float = 1.6
    lambda_rec: float = 1.0
    lambda_alg: float = 0.05
    alg_budget: int = 200
    mcc_weights: MCCWeights = field(default_factory=MCCWeights)
    rec_weights: RecognitionWeights = field(default_factory=RecognitionWeights)


@dataclass(frozen=True)
class StepInput:
    """Input data describing one algorithmic step in a method."""

    name: str
    weighted_algs: tuple[tuple[str, float], ...]
    alg_count: int
    non_zero_offsets: int = 0
    case_states: tuple[Cube5c5e, ...] | None = None
    cp_through_co: bool = False


@dataclass(frozen=True)
class EvaluationReport:
    """Full evaluation breakdown and total cost for a cubing method."""

    method_name: str
    e_mcc_steps: tuple[float, ...]
    e_mcc_total: float
    look_cost: float
    rec_breakdowns: tuple[RecognitionBreakdown, ...]
    rec_total: float
    n_algs: int
    alg_penalty: float
    total_cost: float
    skip_rate: float
    bottlenecks: tuple[tuple[str, float], ...]

    def to_dict(self) -> dict[str, Any]:
        """Serialize the evaluation report to a JSON-compatible dictionary."""
        return {
            "method_name": self.method_name,
            "e_mcc_steps": list(self.e_mcc_steps),
            "e_mcc_total": self.e_mcc_total,
            "look_cost": self.look_cost,
            "rec_breakdowns": [
                {
                    "v_blind": rec.v_blind,
                    "k_min": rec.k_min,
                    "t_offset": rec.t_offset,
                    "t_cp": rec.t_cp,
                    "total_score": rec.total_score,
                    "collision_groups": rec.collision_groups,
                }
                for rec in self.rec_breakdowns
            ],
            "rec_total": self.rec_total,
            "n_algs": self.n_algs,
            "alg_penalty": self.alg_penalty,
            "total_cost": self.total_cost,
            "skip_rate": self.skip_rate,
            "bottlenecks": [[alg, cost] for alg, cost in self.bottlenecks],
        }


def evaluate_method(
    spec: MethodSpec,
    steps: Sequence[StepInput],
    config: EvaluatorConfig | None = None,
) -> EvaluationReport:
    """Evaluate a method specification across its steps and return a full report."""
    cfg = config if config is not None else EvaluatorConfig()

    e_mcc_steps_list: list[float] = []
    rec_breakdowns_list: list[RecognitionBreakdown] = []

    for step in steps:
        e_mcc = expected_mcc(step.weighted_algs, weights=cfg.mcc_weights)
        e_mcc_steps_list.append(e_mcc)

        states = (
            step.case_states
            if step.case_states is not None
            else tuple(case_state_for_alg(alg) for alg, _ in step.weighted_algs)
        )
        rec = score_recognition(
            states,
            non_zero_offsets=step.non_zero_offsets,
            weights=cfg.rec_weights,
            cp_through_co=step.cp_through_co,
        )
        rec_breakdowns_list.append(rec)

    e_mcc_steps = tuple(e_mcc_steps_list)
    rec_breakdowns = tuple(rec_breakdowns_list)

    e_mcc_total = sum(e_mcc_steps, 0.0)
    look_cost = float(cfg.c_look * max(0, spec.looks - 1))
    rec_total = sum((r.total_score for r in rec_breakdowns), 0.0)
    n_algs = spec.total_algs if spec.total_algs > 0 else sum(s.alg_count for s in steps)
    alg_penalty = float(cfg.lambda_alg * max(0, n_algs - cfg.alg_budget))
    total_cost = float(e_mcc_total + look_cost + cfg.lambda_rec * rec_total + alg_penalty)

    unique_algs = {alg for step in steps for alg, _ in step.weighted_algs}
    scored_algs = [
        (alg, score_alg_mcc(alg, weights=cfg.mcc_weights).total_cost)
        for alg in unique_algs
    ]
    scored_algs.sort(key=lambda item: (-item[1], item[0]))
    bottlenecks = tuple(scored_algs[:5])

    return EvaluationReport(
        method_name=spec.name,
        e_mcc_steps=e_mcc_steps,
        e_mcc_total=e_mcc_total,
        look_cost=look_cost,
        rec_breakdowns=rec_breakdowns,
        rec_total=rec_total,
        n_algs=n_algs,
        alg_penalty=alg_penalty,
        total_cost=total_cost,
        skip_rate=float(spec.skip_rate),
        bottlenecks=bottlenecks,
    )
