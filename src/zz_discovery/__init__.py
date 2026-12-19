"""Agentic AI cubing method discovery engine."""

from __future__ import annotations

from .evaluator import EvaluationReport, EvaluatorConfig, StepInput, evaluate_method
from .mcc import MCCBreakdown, MCCWeights, expected_mcc, parse_alg, score_alg_mcc
from .recognition import (
    Cube5c5e,
    RecognitionBreakdown,
    RecognitionWeights,
    case_state_for_alg,
    inverse_alg,
    score_recognition,
)
from .spec import (
    ACTIVE_CORNERS,
    ACTIVE_EDGES,
    PERM_MODES,
    IntermediateStateSpec,
    MethodSpec,
    PieceSpec,
)

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "ACTIVE_CORNERS",
    "ACTIVE_EDGES",
    "PERM_MODES",
    "PieceSpec",
    "IntermediateStateSpec",
    "MethodSpec",
    "parse_alg",
    "MCCWeights",
    "MCCBreakdown",
    "score_alg_mcc",
    "expected_mcc",
    "Cube5c5e",
    "inverse_alg",
    "case_state_for_alg",
    "RecognitionWeights",
    "RecognitionBreakdown",
    "score_recognition",
    "EvaluatorConfig",
    "StepInput",
    "EvaluationReport",
    "evaluate_method",
    "run_baselines",
    "verify_baseline_ordering",
    "SolverBridge",
    "find_solver_binary",
    "MapElitesArchive",
    "EvolutionaryMutator",
    "LLMBottleneckMutator",
    "DiscoveryConfig",
    "run_discovery",
]


def __getattr__(name: str) -> object:
    if name in ("run_baselines", "verify_baseline_ordering"):
        from . import baselines

        return getattr(baselines, name)
    if name in ("SolverBridge", "find_solver_binary"):
        from . import solver_bridge

        return getattr(solver_bridge, name)
    if name == "MapElitesArchive":
        from . import archive

        return archive.MapElitesArchive
    if name in ("EvolutionaryMutator", "LLMBottleneckMutator"):
        from . import mutator

        return getattr(mutator, name)
    if name in ("DiscoveryConfig", "run_discovery"):
        from . import discover

        return getattr(discover, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
