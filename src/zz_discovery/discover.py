"""Seed specs and MAP-Elites discovery loop CLI (`python3 -m zz_discovery.discover`)."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
import random
import time

from .archive import ArchiveConfig, ArchiveEntry, MapElitesArchive
from .evaluator import EvaluatorConfig
from .mutator import EvolutionaryMutator, LLMBottleneckMutator
from .solver_bridge import SolverBridge, canonical_spec_hash
from .spec import (
    ACTIVE_CORNERS,
    ACTIVE_EDGES,
    IntermediateStateSpec,
    PieceSpec,
)

_DEFAULT_ADJUST: tuple[str, ...] = ("", "U", "U'", "U2")
_DEFAULT_GENS: tuple[str, ...] = ("R", "U", "D", "F")


def seed_vanilla_zz_ct() -> IntermediateStateSpec:
    """Vanilla ZZ-CT intermediate state (FR solved, all CO=0, <R,U,D,F>)."""
    pieces: dict[str, PieceSpec] = {
        corner: PieceSpec(piece=corner, perm="any", orient_offset=0)
        for corner in ACTIVE_CORNERS
    }
    for edge in ACTIVE_EDGES:
        pieces[edge] = PieceSpec(
            piece=edge,
            perm=("solved" if edge == "FR" else "any"),
            orient_offset=0,
        )
    return IntermediateStateSpec(
        name="seed_vanilla_zz_ct",
        pieces=pieces,
        step1_gens=_DEFAULT_GENS,
        step2_gens=_DEFAULT_GENS,
        allowed_pre_adjust=_DEFAULT_ADJUST,
        allowed_post_adjust=_DEFAULT_ADJUST,
    )


def seed_twisted_zz_ct() -> IntermediateStateSpec:
    """Trangium's 2022 Twisted ZZ-CT via virtual DFR-slot twist conjugate.

    Expresses `v * S_vanilla * v^-1` with `dfr_virtual_twist=2`:
    - When DFR piece is in DFR slot: all corners CO=0 (21 PLLs + 1 skip).
    - When DFR piece is in U-layer slot u: co[DFR]=2, co[u]=1, other 3 U-slots CO=0 (72 Twisted TTLLs).
    Total: exact 104 Twisted TSLE + 93 (21 PLL + 72 Twisted TTLL) = 197 algs.
    """
    pieces: dict[str, PieceSpec] = {
        corner: PieceSpec(piece=corner, perm="any", orient_offset=0)
        for corner in ACTIVE_CORNERS
    }
    for edge in ACTIVE_EDGES:
        pieces[edge] = PieceSpec(
            piece=edge,
            perm=("solved" if edge == "FR" else "any"),
            orient_offset=0,
        )
    return IntermediateStateSpec(
        name="seed_twisted_zz_ct",
        pieces=pieces,
        step1_gens=_DEFAULT_GENS,
        step2_gens=_DEFAULT_GENS,
        allowed_pre_adjust=_DEFAULT_ADJUST,
        allowed_post_adjust=_DEFAULT_ADJUST,
        dfr_virtual_twist=2,
    )


def seed_wv_pll() -> IntermediateStateSpec:
    """Exact 21-PLL intermediate state (DFR solved, FR solved, all CO=0, <R,U,D,F>).

    Enumerates to 509 Step 1 OLS-EO + 21 Step 2 PLL = 530 algs (1.39% Step 2 skip rate).
    """
    pieces: dict[str, PieceSpec] = {}
    for corner in ACTIVE_CORNERS:
        perm = "solved" if corner == "DFR" else "any"
        pieces[corner] = PieceSpec(piece=corner, perm=perm, orient_offset=0)
    for edge in ACTIVE_EDGES:
        perm = "solved" if edge == "FR" else "any"
        pieces[edge] = PieceSpec(
            piece=edge,
            perm=perm,
            orient_offset=0,
        )
    return IntermediateStateSpec(
        name="seed_wv_pll",
        pieces=pieces,
        step1_gens=_DEFAULT_GENS,
        step2_gens=_DEFAULT_GENS,
        allowed_pre_adjust=_DEFAULT_ADJUST,
        allowed_post_adjust=_DEFAULT_ADJUST,
    )


def default_seeds() -> list[IntermediateStateSpec]:
    """Return the three built-in full-coverage <R,U,D,F> seed specs."""
    return [seed_vanilla_zz_ct(), seed_twisted_zz_ct(), seed_wv_pll()]


@dataclass(frozen=True)
class DiscoveryConfig:
    """Configuration for a MAP-Elites discovery run."""

    generations: int = 10
    batch_size: int = 6
    hard_alg_budget: int = 220
    top_k: int = 3
    max_cases_per_step: int | None = None
    min_required_coverage: float = 1.0
    seed: int = 42
    checkpoint_path: Path | None = None
    report_md_path: Path | None = None
    llm_url: str | None = None
    llm_model: str | None = None
    resume_path: Path | None = None


@dataclass(frozen=True)
class DiscoveryStats:
    """Aggregate execution counters for a discovery run."""

    evaluated: int
    pruned: int
    rejected_coverage: int
    inserted: int
    cache_hits: int
    elapsed_s: float


def _build_archive_config(config: DiscoveryConfig) -> ArchiveConfig:
    base_bins = (0, 50, 100, 150, 200, 220)
    alg_bins = (
        base_bins
        if config.hard_alg_budget <= base_bins[-1]
        else base_bins + (config.hard_alg_budget,)
    )
    return ArchiveConfig(
        alg_bins=alg_bins,
        min_required_coverage=config.min_required_coverage,
    )


def run_discovery(
    config: DiscoveryConfig,
    bridge: SolverBridge | None = None,
    eval_config: EvaluatorConfig | None = None,
    *,
    archive: MapElitesArchive | None = None,
    seeds: Sequence[IntermediateStateSpec] | None = None,
    verbose: bool = False,
) -> tuple[MapElitesArchive, DiscoveryStats]:
    """Run the MAP-Elites evolutionary (or LLM-bottleneck) discovery loop."""
    t0 = time.perf_counter()
    rng = random.Random(config.seed)
    solver_bridge = bridge if bridge is not None else SolverBridge()
    ev_cfg = eval_config if eval_config is not None else EvaluatorConfig()

    if archive is not None:
        arch = archive
    elif config.resume_path is not None and Path(config.resume_path).is_file():
        arch = MapElitesArchive.load_json(Path(config.resume_path))
    else:
        arch = MapElitesArchive(config=_build_archive_config(config))

    evo_mutator = EvolutionaryMutator(rng=rng)
    llm_mutator: LLMBottleneckMutator | None = None
    if config.llm_url and config.llm_model:
        llm_mutator = LLMBottleneckMutator(
            endpoint_url=config.llm_url,
            model=config.llm_model,
            fallback=evo_mutator,
        )

    evaluated = 0
    pruned = 0
    rejected_coverage = 0
    inserted = 0
    cache_hits = 0

    def _evaluate_and_insert(
        spec: IntermediateStateSpec,
        generation: int,
        parent_name: str | None,
        mutation_op: str,
    ) -> None:
        nonlocal evaluated, pruned, rejected_coverage, inserted, cache_hits
        evaluated += 1
        res = solver_bridge.evaluate_candidate(
            spec,
            config=ev_cfg,
            hard_alg_budget=config.hard_alg_budget,
            top_k=config.top_k,
            max_cases_per_step=config.max_cases_per_step,
            min_required_coverage=config.min_required_coverage,
        )
        if res.cache_hit:
            cache_hits += 1
        if res.pruned:
            pruned += 1
            return
        if res.report is None:
            rejected_coverage += 1
            return
        entry = ArchiveEntry(
            spec=spec,
            spec_hash=canonical_spec_hash(spec),
            report=res.report,
            generation=generation,
            parent_name=parent_name,
            mutation_op=mutation_op,
            solve_coverage=res.min_coverage,
            step1_skip_rate=res.step1_skip_rate,
            step2_skip_rate=res.step2_skip_rate,
        )
        if arch.insert(entry):
            inserted += 1

    if len(arch) == 0:
        seed_specs = list(seeds) if seeds is not None else default_seeds()
        for spec in seed_specs:
            _evaluate_and_insert(spec, generation=0, parent_name=None, mutation_op="seed")
        if verbose:
            print(
                f"[gen 0] elites={len(arch)} evaluated={evaluated} "
                f"pruned={pruned} rejected_cov={rejected_coverage} "
                f"inserted={inserted} cache_hits={cache_hits}",
                flush=True,
            )
        if config.checkpoint_path is not None:
            arch.save_json(Path(config.checkpoint_path))

    for gen in range(1, config.generations + 1):
        if len(arch) == 0:
            break
        for _ in range(config.batch_size):
            parent = arch.sample_parent(rng)
            if llm_mutator is not None:
                mut = llm_mutator.mutate(parent.spec, report=parent.report, generation=gen)
            else:
                mut = evo_mutator.mutate(parent.spec, generation=gen)
            _evaluate_and_insert(
                mut.spec,
                generation=gen,
                parent_name=parent.spec.name,
                mutation_op=mut.op_name,
            )
        if verbose:
            print(
                f"[gen {gen}] elites={len(arch)} evaluated={evaluated} "
                f"pruned={pruned} rejected_cov={rejected_coverage} "
                f"inserted={inserted} cache_hits={cache_hits}",
                flush=True,
            )
        if config.checkpoint_path is not None:
            arch.save_json(Path(config.checkpoint_path))

    if config.report_md_path is not None:
        report_path = Path(config.report_md_path)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(
            arch.summary_markdown() + "\n",
            encoding="utf-8",
            newline="\n",
        )

    elapsed_s = time.perf_counter() - t0
    stats = DiscoveryStats(
        evaluated=evaluated,
        pruned=pruned,
        rejected_coverage=rejected_coverage,
        inserted=inserted,
        cache_hits=cache_hits,
        elapsed_s=elapsed_s,
    )
    return arch, stats


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python3 -m zz_discovery.discover",
        description="Run the MAP-Elites cubing method discovery loop.",
    )
    parser.add_argument("--generations", type=int, default=10)
    parser.add_argument("--batch-size", type=int, default=6)
    parser.add_argument("--budget", type=int, default=220)
    parser.add_argument("--top-k", type=int, default=3)
    parser.add_argument("--max-cases-per-step", type=int, default=None)
    parser.add_argument("--min-coverage", type=float, default=1.0)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--report-md", type=Path, default=None)
    parser.add_argument("--resume", type=Path, default=None)
    parser.add_argument("--llm-url", type=str, default=None)
    parser.add_argument("--llm-model", type=str, default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    config = DiscoveryConfig(
        generations=args.generations,
        batch_size=args.batch_size,
        hard_alg_budget=args.budget,
        top_k=args.top_k,
        max_cases_per_step=args.max_cases_per_step,
        min_required_coverage=args.min_coverage,
        seed=args.seed,
        checkpoint_path=args.out,
        report_md_path=args.report_md,
        resume_path=args.resume,
        llm_url=args.llm_url,
        llm_model=args.llm_model,
    )
    archive, stats = run_discovery(config, verbose=True)
    print(
        f"Stats: evaluated={stats.evaluated} pruned={stats.pruned} "
        f"rejected_coverage={stats.rejected_coverage} inserted={stats.inserted} "
        f"cache_hits={stats.cache_hits} elapsed_s={stats.elapsed_s:.2f}"
    )
    print()
    print(archive.summary_markdown())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
