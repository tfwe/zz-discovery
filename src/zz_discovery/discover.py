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


def seed_dfr_slot_dual() -> IntermediateStateSpec:
    """Slot-dual ZZ-CT intermediate state (DFR solved, FR any, all CO=0, <R,U,D,F>).

    Enumerates to 104 Step 1 + 93 Step 2 = 197 algs (0.278% Step 2 skip rate).
    """
    pieces: dict[str, PieceSpec] = {
        corner: PieceSpec(
            piece=corner,
            perm=("solved" if corner == "DFR" else "any"),
            orient_offset=0,
        )
        for corner in ACTIVE_CORNERS
    }
    for edge in ACTIVE_EDGES:
        pieces[edge] = PieceSpec(piece=edge, perm="any", orient_offset=0)
    return IntermediateStateSpec(
        name="seed_dfr_slot_dual",
        pieces=pieces,
        step1_gens=_DEFAULT_GENS,
        step2_gens=_DEFAULT_GENS,
        allowed_pre_adjust=_DEFAULT_ADJUST,
        allowed_post_adjust=_DEFAULT_ADJUST,
    )


def seed_partial_co_cp() -> IntermediateStateSpec:
    """CP-first / 2GLL intermediate state (U-layer CP cyclic, FR+DFR solved, 4 U-corners CO=None).

    Enumerates to 116 Step 1 (<R,U,D,F>) + 84 Step 2 (2-gen <R,U> 2GLL) = 200 algs
    with 100% solve coverage and 0.309% Step 2 skip rate (4/1296).
    """
    pieces: dict[str, PieceSpec] = {}
    for corner in ACTIVE_CORNERS:
        if corner == "DFR":
            pieces[corner] = PieceSpec(piece=corner, perm="solved", orient_offset=0)
        else:
            pieces[corner] = PieceSpec(piece=corner, perm="any", orient_offset=None)
    for edge in ACTIVE_EDGES:
        pieces[edge] = PieceSpec(
            piece=edge,
            perm=("solved" if edge == "FR" else "any"),
            orient_offset=0,
        )
    return IntermediateStateSpec(
        name="seed_partial_co_cp",
        pieces=pieces,
        step1_gens=_DEFAULT_GENS,
        step2_gens=("R", "U"),
        allowed_pre_adjust=_DEFAULT_ADJUST,
        allowed_post_adjust=_DEFAULT_ADJUST,
        u_cp_solved=True,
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
    stepping_stone_max_algs: int | None = None
    include_slot_dual_seed: bool = False
    include_cp_first_seed: bool = False


@dataclass(frozen=True)
class DiscoveryStats:
    """Aggregate execution counters for a discovery run."""

    evaluated: int
    pruned: int
    rejected_coverage: int
    inserted: int
    cache_hits: int
    elapsed_s: float


def _effective_max_algs(config: DiscoveryConfig) -> int:
    if (
        config.stepping_stone_max_algs is not None
        and config.stepping_stone_max_algs > config.hard_alg_budget
    ):
        return config.stepping_stone_max_algs
    return config.hard_alg_budget


def _budget_filter(config: DiscoveryConfig) -> int | None:
    if (
        config.stepping_stone_max_algs is not None
        and config.stepping_stone_max_algs > config.hard_alg_budget
    ):
        return config.hard_alg_budget
    return None


def _build_archive_config(config: DiscoveryConfig) -> ArchiveConfig:
    base_bins = (0, 50, 100, 150, 200, 220)
    effective_max = _effective_max_algs(config)
    if (
        config.stepping_stone_max_algs is not None
        and config.stepping_stone_max_algs > max(base_bins[-1], config.hard_alg_budget)
    ):
        edges = list(base_bins)
        if config.hard_alg_budget > edges[-1]:
            edges.append(config.hard_alg_budget)
        cursor = ((edges[-1] // 100) + 1) * 100
        while cursor < config.stepping_stone_max_algs:
            if (
                cursor - edges[-1] >= 40
                and config.stepping_stone_max_algs - cursor >= 40
            ):
                edges.append(cursor)
            cursor += 100
        edges.append(config.stepping_stone_max_algs)
        alg_bins = tuple(edges)
    elif effective_max <= base_bins[-1]:
        alg_bins = base_bins
    else:
        alg_bins = base_bins + (effective_max,)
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

    effective_max_algs = _effective_max_algs(config)
    max_algs_filter = _budget_filter(config)

    if archive is not None:
        arch = archive
    elif config.resume_path is not None and Path(config.resume_path).is_file():
        loaded = MapElitesArchive.load_json(Path(config.resume_path))
        if loaded.config.alg_bins[-1] < effective_max_algs:
            expanded = MapElitesArchive(config=_build_archive_config(config))
            for entry in loaded.elites():
                expanded.insert(entry)
            arch = expanded
        else:
            arch = loaded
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
            hard_alg_budget=effective_max_algs,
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
        if seeds is None and config.include_slot_dual_seed:
            seed_specs.append(seed_dfr_slot_dual())
        if seeds is None and config.include_cp_first_seed:
            seed_specs.append(seed_partial_co_cp())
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
                mut = llm_mutator.mutate(
                    parent.spec,
                    report=parent.report,
                    generation=gen,
                    max_algs=config.hard_alg_budget,
                    stepping_stone_max_algs=config.stepping_stone_max_algs,
                )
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
            arch.summary_markdown(max_algs_filter=max_algs_filter) + "\n",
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
    parser.add_argument("--stepping-stone-max-algs", type=int, default=None)
    parser.add_argument("--include-slot-dual-seed", action="store_true", default=False)
    parser.add_argument("--include-cp-first-seed", action="store_true", default=False)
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
        stepping_stone_max_algs=args.stepping_stone_max_algs,
        include_slot_dual_seed=args.include_slot_dual_seed,
        include_cp_first_seed=args.include_cp_first_seed,
    )
    archive, stats = run_discovery(config, verbose=True)
    print(
        f"Stats: evaluated={stats.evaluated} pruned={stats.pruned} "
        f"rejected_coverage={stats.rejected_coverage} inserted={stats.inserted} "
        f"cache_hits={stats.cache_hits} elapsed_s={stats.elapsed_s:.2f}"
    )
    print()
    print(archive.summary_markdown(max_algs_filter=_budget_filter(config)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
