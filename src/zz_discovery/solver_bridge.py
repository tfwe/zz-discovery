"""Python bridge to the Rust `zz-solver` JSON-over-stdio CLI binary."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
from typing import Any

from .evaluator import EvaluationReport, EvaluatorConfig, StepInput, evaluate_method
from .mcc import score_alg_mcc
from .recognition import Cube5c5e
from .spec import IntermediateStateSpec, MethodSpec


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def find_solver_binary() -> Path:
    """Locate the `zz-solver` binary via `ZZ_SOLVER_BIN` or cargo target directories."""
    env_override = os.environ.get("ZZ_SOLVER_BIN")
    if env_override:
        candidate = Path(env_override)
        if candidate.is_file():
            return candidate
        raise FileNotFoundError(
            f"ZZ_SOLVER_BIN points to missing file: {candidate}"
        )

    root = _repo_root()
    exe_suffix = ".exe" if os.name == "nt" else ""
    for profile in ("release", "debug"):
        candidate = root / "target" / profile / f"zz-solver{exe_suffix}"
        if candidate.is_file():
            return candidate

    raise FileNotFoundError(
        "zz-solver binary not found. Build it in WSL2 with: cargo build --release"
    )


class SolverBridge:
    """Subprocess client wrapping `zz-solver` (`apply`, `enumerate`, `solve`)."""

    def __init__(self, binary: Path | None = None) -> None:
        self.binary = Path(binary) if binary is not None else find_solver_binary()

    def _run(self, subcommand: str, payload: dict[str, Any]) -> dict[str, Any]:
        proc = subprocess.run(
            [str(self.binary), subcommand],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        if proc.returncode != 0:
            err = proc.stderr.strip() or proc.stdout.strip() or "unknown error"
            raise RuntimeError(
                f"zz-solver {subcommand} failed (exit {proc.returncode}): {err}"
            )
        try:
            data = json.loads(proc.stdout)
        except json.JSONDecodeError as exc:
            raise RuntimeError(
                f"zz-solver {subcommand} returned invalid JSON: {exc}"
            ) from exc
        if not isinstance(data, dict):
            raise RuntimeError(
                f"zz-solver {subcommand} expected JSON object, got {type(data).__name__}"
            )
        return data

    def apply_alg(self, alg: str) -> Cube5c5e:
        """Apply an algorithm string using the Rust cube engine and return Cube5c5e."""
        data = self._run("apply", {"alg": alg})
        return Cube5c5e(
            cp=tuple(int(x) for x in data["cp"]),
            co=tuple(int(x) for x in data["co"]),
            ep=tuple(int(x) for x in data["ep"]),
            eo=tuple(int(x) for x in data["eo"]),
        )

    def enumerate_spec(
        self,
        spec: IntermediateStateSpec,
        hard_alg_budget: int = 220,
    ) -> dict[str, Any]:
        """Enumerate canonical Step 1 / Step 2 case counts and skip rates."""
        return self._run(
            "enumerate",
            {
                "spec": spec.to_dict(),
                "hard_alg_budget": hard_alg_budget,
            },
        )

    def solve_spec(
        self,
        spec: IntermediateStateSpec,
        *,
        hard_alg_budget: int = 220,
        top_k: int = 3,
        slack: int = 1,
        max_depth: int = 16,
        max_nodes: int = 2_000_000,
        max_cases_per_step: int | None = None,
    ) -> dict[str, Any]:
        """Enumerate and solve canonical cases returning top-k verified algs per case."""
        return self._run(
            "solve",
            {
                "spec": spec.to_dict(),
                "hard_alg_budget": hard_alg_budget,
                "top_k": top_k,
                "slack": slack,
                "max_depth": max_depth,
                "max_nodes": max_nodes,
                "max_cases_per_step": max_cases_per_step,
            },
        )

    def solve_and_evaluate(
        self,
        method_spec: MethodSpec,
        config: EvaluatorConfig | None = None,
        *,
        hard_alg_budget: int = 220,
        top_k: int = 3,
        slack: int = 1,
        max_depth: int = 16,
        max_nodes: int = 2_000_000,
        max_cases_per_step: int | None = None,
    ) -> EvaluationReport | None:
        """Solve a MethodSpec's intermediate state and evaluate via MCC + recognition.

        Returns `None` if enumeration prunes the method under `hard_alg_budget`.
        """
        if method_spec.intermediate is None:
            raise ValueError("method_spec.intermediate must not be None")

        cfg = config if config is not None else EvaluatorConfig()
        solved = self.solve_spec(
            method_spec.intermediate,
            hard_alg_budget=hard_alg_budget,
            top_k=top_k,
            slack=slack,
            max_depth=max_depth,
            max_nodes=max_nodes,
            max_cases_per_step=max_cases_per_step,
        )
        if solved["pruned"]:
            return None

        def _build_step(
            name: str,
            cases: list[dict[str, Any]],
            alg_count: int,
            non_zero_offsets: int,
        ) -> StepInput:
            weighted_algs: list[tuple[str, float]] = []
            case_states: list[Cube5c5e] = []
            for entry in cases:
                algs: list[str] = entry.get("algs", [])
                if not algs:
                    continue
                best_alg = min(
                    algs,
                    key=lambda a: (score_alg_mcc(a, cfg.mcc_weights).total_cost, a),
                )
                weight = float(entry["multiplicity"])
                weighted_algs.append((best_alg, weight))
                case_states.append(
                    Cube5c5e(
                        cp=tuple(int(x) for x in entry["cp"]),
                        co=tuple(int(x) for x in entry["co"]),
                        ep=tuple(int(x) for x in entry["ep"]),
                        eo=tuple(int(x) for x in entry["eo"]),
                    )
                )
            if not weighted_algs:
                raise RuntimeError(f"No solved algorithms returned for step {name!r}")
            return StepInput(
                name=name,
                weighted_algs=tuple(weighted_algs),
                alg_count=alg_count,
                non_zero_offsets=non_zero_offsets,
                case_states=tuple(case_states),
            )

        steps: list[StepInput] = []
        if solved["step1_solved"]:
            steps.append(
                _build_step(
                    f"{method_spec.name} Step 1",
                    solved["step1_solved"],
                    int(solved["step1_case_count"]),
                    method_spec.intermediate.non_zero_orient_offsets(),
                )
            )
        if solved["step2_solved"]:
            steps.append(
                _build_step(
                    f"{method_spec.name} Step 2",
                    solved["step2_solved"],
                    int(solved["step2_case_count"]),
                    0,
                )
            )

        evaluated_spec = MethodSpec(
            name=method_spec.name,
            intermediate=method_spec.intermediate,
            step1_alg_count=int(solved["step1_case_count"]),
            step2_alg_count=int(solved["step2_case_count"]),
            looks=method_spec.looks,
            skip_rate=float(solved["step2_skip_rate"]),
            notes=method_spec.notes,
        )
        return evaluate_method(evaluated_spec, steps, config=cfg)
