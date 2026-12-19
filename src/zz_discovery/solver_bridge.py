"""Python bridge to the Rust `zz-solver` JSON-over-stdio CLI binary."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
from typing import Any

from .evaluator import EvaluationReport, EvaluatorConfig, StepInput, evaluate_method
from .mcc import score_alg_mcc
from .recognition import Cube5c5e
from .spec import IntermediateStateSpec, MethodSpec


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def canonical_spec_hash(spec: IntermediateStateSpec) -> str:
    """Return deterministic SHA-256 hex digest for an IntermediateStateSpec."""
    encoded = json.dumps(
        spec.to_dict(),
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class SolveEvaluationResult:
    """Result of enumerating, solving, coverage-checking, and evaluating a candidate."""

    report: EvaluationReport | None
    pruned: bool
    step1_coverage: float
    step2_coverage: float
    min_coverage: float
    unsolved_cases: int
    elapsed_ms: int
    cache_hit: bool
    step1_skip_rate: float = 0.0
    step2_skip_rate: float = 0.0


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

    def __init__(
        self,
        binary: Path | None = None,
        *,
        enable_cache: bool = True,
    ) -> None:
        self.binary = Path(binary) if binary is not None else find_solver_binary()
        self._enable_cache = enable_cache
        self._enum_cache: dict[tuple[str, int], dict[str, Any]] = {}
        self._solve_cache: dict[tuple[str, int, int, int | None], dict[str, Any]] = {}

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

    def _build_step(
        self,
        name: str,
        cases: list[dict[str, Any]],
        alg_count: int,
        non_zero_offsets: int,
        cfg: EvaluatorConfig,
        *,
        cp_through_co: bool = False,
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
            cp_through_co=cp_through_co,
        )

    def evaluate_candidate(
        self,
        spec: IntermediateStateSpec,
        config: EvaluatorConfig | None = None,
        *,
        hard_alg_budget: int = 220,
        top_k: int = 3,
        max_cases_per_step: int | None = None,
        min_required_coverage: float = 1.0,
        looks: int = 2,
        slack: int = 1,
        max_depth: int = 18,
        max_nodes: int = 10_000_000,
    ) -> SolveEvaluationResult:
        """Enumerate, solve with caching, enforce coverage guard, and evaluate a spec."""
        t0 = time.perf_counter()
        cfg = config if config is not None else EvaluatorConfig()
        spec_hash = canonical_spec_hash(spec)

        enum_key = (spec_hash, hard_alg_budget)
        enum_hit = False
        if self._enable_cache and enum_key in self._enum_cache:
            enum_res = self._enum_cache[enum_key]
            enum_hit = True
        else:
            enum_res = self.enumerate_spec(spec, hard_alg_budget=hard_alg_budget)
            if self._enable_cache:
                self._enum_cache[enum_key] = enum_res

        if enum_res.get("pruned", False):
            elapsed_ms = int((time.perf_counter() - t0) * 1000)
            return SolveEvaluationResult(
                report=None,
                pruned=True,
                step1_coverage=0.0,
                step2_coverage=0.0,
                min_coverage=0.0,
                unsolved_cases=0,
                elapsed_ms=elapsed_ms,
                cache_hit=enum_hit,
                step1_skip_rate=float(enum_res.get("step1_skip_rate", 0.0)),
                step2_skip_rate=float(enum_res.get("step2_skip_rate", 0.0)),
            )

        solve_key = (spec_hash, hard_alg_budget, top_k, max_cases_per_step)
        solve_hit = False
        if self._enable_cache and solve_key in self._solve_cache:
            solved = self._solve_cache[solve_key]
            solve_hit = True
        else:
            solved = self.solve_spec(
                spec,
                hard_alg_budget=hard_alg_budget,
                top_k=top_k,
                slack=slack,
                max_depth=max_depth,
                max_nodes=max_nodes,
                max_cases_per_step=max_cases_per_step,
            )
            if self._enable_cache:
                self._solve_cache[solve_key] = solved

        s1_skip = float(solved.get("step1_skip_rate", enum_res.get("step1_skip_rate", 0.0)))
        s2_skip = float(solved.get("step2_skip_rate", enum_res.get("step2_skip_rate", 0.0)))
        cache_hit = enum_hit and solve_hit

        if solved.get("pruned", False):
            elapsed_ms = int((time.perf_counter() - t0) * 1000)
            return SolveEvaluationResult(
                report=None,
                pruned=True,
                step1_coverage=0.0,
                step2_coverage=0.0,
                min_coverage=0.0,
                unsolved_cases=0,
                elapsed_ms=elapsed_ms,
                cache_hit=cache_hit,
                step1_skip_rate=s1_skip,
                step2_skip_rate=s2_skip,
            )

        s1_cases: list[dict[str, Any]] = solved.get("step1_solved", [])
        s2_cases: list[dict[str, Any]] = solved.get("step2_solved", [])

        s1_solved_count = sum(1 for c in s1_cases if c.get("algs"))
        s2_solved_count = sum(1 for c in s2_cases if c.get("algs"))
        step1_coverage = (s1_solved_count / len(s1_cases)) if s1_cases else 1.0
        step2_coverage = (s2_solved_count / len(s2_cases)) if s2_cases else 1.0
        min_coverage = min(step1_coverage, step2_coverage)
        unsolved_cases = (len(s1_cases) - s1_solved_count) + (len(s2_cases) - s2_solved_count)

        if min_coverage < min_required_coverage:
            elapsed_ms = int((time.perf_counter() - t0) * 1000)
            return SolveEvaluationResult(
                report=None,
                pruned=False,
                step1_coverage=step1_coverage,
                step2_coverage=step2_coverage,
                min_coverage=min_coverage,
                unsolved_cases=unsolved_cases,
                elapsed_ms=elapsed_ms,
                cache_hit=cache_hit,
                step1_skip_rate=s1_skip,
                step2_skip_rate=s2_skip,
            )

        steps: list[StepInput] = []
        step1_cp_through_co = bool(
            spec.u_cp_solved
            and any(
                spec.pieces[c].orient_offset is None
                for c in ("UFR", "UFL", "UBL", "UBR")
            )
        )
        if s1_solved_count > 0:
            steps.append(
                self._build_step(
                    f"{spec.name} Step 1",
                    s1_cases,
                    int(solved["step1_case_count"]),
                    spec.non_zero_orient_offsets(),
                    cfg,
                    cp_through_co=step1_cp_through_co,
                )
            )
        if s2_solved_count > 0:
            steps.append(
                self._build_step(
                    f"{spec.name} Step 2",
                    s2_cases,
                    int(solved["step2_case_count"]),
                    0,
                    cfg,
                )
            )

        evaluated_spec = MethodSpec(
            name=spec.name,
            intermediate=spec,
            step1_alg_count=int(solved["step1_case_count"]),
            step2_alg_count=int(solved["step2_case_count"]),
            looks=looks,
            skip_rate=s2_skip,
        )
        report = evaluate_method(evaluated_spec, steps, config=cfg)
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        return SolveEvaluationResult(
            report=report,
            pruned=False,
            step1_coverage=step1_coverage,
            step2_coverage=step2_coverage,
            min_coverage=min_coverage,
            unsolved_cases=unsolved_cases,
            elapsed_ms=elapsed_ms,
            cache_hit=cache_hit,
            step1_skip_rate=s1_skip,
            step2_skip_rate=s2_skip,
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

        steps: list[StepInput] = []
        step1_cp_through_co = bool(
            method_spec.intermediate.u_cp_solved
            and any(
                method_spec.intermediate.pieces[c].orient_offset is None
                for c in ("UFR", "UFL", "UBL", "UBR")
            )
        )
        if solved["step1_solved"]:
            steps.append(
                self._build_step(
                    f"{method_spec.name} Step 1",
                    solved["step1_solved"],
                    int(solved["step1_case_count"]),
                    method_spec.intermediate.non_zero_orient_offsets(),
                    cfg,
                    cp_through_co=step1_cp_through_co,
                )
            )
        if solved["step2_solved"]:
            steps.append(
                self._build_step(
                    f"{method_spec.name} Step 2",
                    solved["step2_solved"],
                    int(solved["step2_case_count"]),
                    0,
                    cfg,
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
