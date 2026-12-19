from __future__ import annotations

from .evaluator import EvaluationReport, EvaluatorConfig, StepInput, evaluate_method
from .spec import ACTIVE_CORNERS, ACTIVE_EDGES, IntermediateStateSpec, MethodSpec, PieceSpec

_FR_INSERT_ALGS: tuple[str, ...] = (
    "R U' R'",
    "R U R'",
    "U R U' R'",
    "U' R U R'",
    "R U2 R' U' R U R'",
)

_OCLL_ALGS: tuple[str, ...] = (
    "R U R' U R U2 R'",
    "R U2 R' U' R U' R'",
    "R U2 R2 U' R2 U' R2 U2 R",
    "R U R' U R U' R' U R U2 R'",
    "F R' F' L F R F' L'",
    "R' F' L F R F' L' F",
    "R2 D R' U2 R D' R' U2 R'",
)

_PLL_ALGS: tuple[str, ...] = (
    "R U' R U R U R U' R' U' R2",
    "R2 U R U R' U' R' U' R' U R'",
    "R2 U2 R U2 R2 U2 R2 U2 R U2 R2",
    "R' U' R U' R U R U' R' U R U R2 U' R'",
    "R' F R' B2 R F' R' B2 R2",
    "R2 B2 R F R' B2 R F' R",
    "R B' R' F R B R' F' R B R' F R B' R' F'",
    "R U R' U' R' F R2 U' R' U' R U R' F'",
    "R U R' F' R U R' U' R' F R2 U' R'",
    "R' U L' U2 R U' R' U2 R L",
    "F R U' R' U' R U R' F' R U R' U' R' F R F'",
    "R' U' F' R U R' U' R' F R2 U' R' U' R U R' U R",
    "R U' R' U' R U R D R' U' R D' R' U2 R'",
    "R' U2 R U2 R' F R U R' U' R' F' R2",
    "R' U R' U' R D' R' D R' U D' R2 U' R2 D R2",
    "R U R' U R U R' F' R U R' U' R' F R2 U' R' U2 R U' R'",
    "R' U R U' R' F' U' F R U R' F R' F' R U' R",
    "R2 U R' U R' U' R U' R2 D U' R' U R D'",
    "R' U' R U D' R2 U R' U R U' R U' R2 D",
    "R2 U' R U' R U R' U R2 D' U R U' R' D",
    "R U R' U' D R2 U' R U' R' U R' U R2 D'",
)

_WV_ALGS: tuple[str, ...] = (
    "R U' R'",
    "R U2 R'",
    "U R U' R'",
    "R2 D R' U' R D' R2 U' R U' R'",
    "R U' R' U' R U' R'",
    "R U2 R' U' R U' R'",
    "R U' R' U R U2 R'",
    "R U' R' U2 R U R'",
    "U R U2 R' U' R U' R'",
    "U' R U' R' U R U' R'",
    "U2 R U' R' U' R U' R'",
    "R U R' U' R U R' U' R U' R'",
    "R U2 R2 U' R U' R' U2 R",
    "R U' R' U R' U' R U' R' U2 R",
    "R2 D R' U2 R D' R' U' R'",
    "R U R' U R U' R' U R U2 R'",
    "R' U' R U' R' U2 R2 U' R'",
    "R U' R' U R U R' U' R U' R'",
    "U R U' R' U' R U' R' U R U' R'",
    "R U' R' U2 R U2 R' U' R U' R'",
    "U2 R U2 R' U' R U' R'",
    "U' R U2 R' U R U R'",
    "R U' R2 U2 R U R' U R",
    "R U R' U' R U' R' U2 R U' R'",
    "U R U' R' U2 R U R' U R U' R'",
    "R U2 R' U R U' R' U R U2 R'",
    "R' D' R U R' D R U' R U' R'",
)

_TSLE_ALGS: tuple[str, ...] = (
    "R U R' U' R U R'",
    "R U2 R' U' R U R'",
    "U R U' R' U2 R U R'",
    "R' D' R U R' D R",
    "R' D' R U2 R' D R",
    "R' D' R U' R' D R",
    "F R' F' L F R F' L'",
    "R' F' L F R F' L' F",
    "R U R' U2 R U' R'",
    "R U' R' U2 R U' R' U R U R'",
    "R' D' R U R' D R U' R U R'",
    "R2 D R' U' R D' R2 U R U' R'",
    "R U R' U' R' D' R U R' D R",
    "U' R' D' R U R' D R U R U' R'",
    "R U' R' U R' D' R U R' D R",
    "U R' D' R U2 R' D R",
    "U' R' D' R U' R' D R",
    "R U' R' U' R U2 R'",
)

_TTLL_ALGS: tuple[str, ...] = (
    "R' F R' B2 R F' R' B2 R2",
    "R2 B2 R F R' B2 R F' R",
    "R' U L' U2 R U' R' U2 R L",
    "R2 U R' U R' U' R U' R2 D U' R' U R D'",
    "R' U' R U D' R2 U R' U R U' R U' R2 D",
    "R2 U' R U' R U R' U R2 D' U R U' R' D",
    "R U R' U' D R2 U' R U' R' U R' U R2 D'",
    "R U' R' U' R U R D R' U' R D' R' U2 R'",
    "R' U2 R U2 R' F R U R' U' R' F' R2",
    "R U R' U' R' F R2 U' R' U' R U R' F'",
    "R U R' F' R U R' U' R' F R2 U' R'",
    "R2 U R2 U' R2 U' R2 U R2 U' R2 U",
    "R2 U R2 U' R2 U2 R2 U R2 U' R2 U2",
    "U' R2 U R2 U' R2 U R2 U R2 U' R2",
    "U2 R2 U R2 U' R2 U2 R2 U R2 U' R2",
    "R U' R U R U R U' R' U' R2",
    "R2 U R U R' U' R' U' R' U R'",
    "R2 U2 R U2 R2 U2 R2 U2 R U2 R2",
)

_TWISTED_TSLE_ALGS: tuple[str, ...] = (
    "R U R'",
    "R U' R'",
    "R U2 R'",
    "U R U' R'",
    "U' R U R'",
    "U2 R U' R'",
    "R U R' U R U' R'",
    "R U' R' U' R U R'",
    "R U2 R' U' R U' R'",
    "U R U2 R' U R U' R'",
    "R U R' U' R U2 R'",
    "U' R U R' U R U' R'",
    "R' D' R U R' D R",
    "U2 R U R' U' R U R'",
    "R U2 R' U R U2 R'",
    "U R U' R' U' R U R'",
)

_TWISTED_TTLL_ALGS: tuple[str, ...] = (
    "R' D' R U R' D R U'",
    "R' D' R U2 R' D R U2",
    "R' D' R U' R' D R U",
    "U R' D' R U' R' D R",
    "U2 R' D' R U2 R' D R",
    "U' R' D' R U R' D R",
    "R U' R U R U R U' R' U' R2",
    "R2 U R U R' U' R' U' R' U R'",
    "R2 U2 R U2 R2 U2 R2 U2 R U2 R2",
    "R U R' U' R' F R2 U' R' U' R U R' F'",
    "R U R' F' R U R' U' R' F R2 U' R'",
    "R U2 R2 U' R2 U' R2 U2 R",
    "R U R' U R U' R' U R U2 R'",
    "R2 D R' U2 R D' R' U2 R'",
    "R2 D' R U2 R' D R U2 R",
    "R U R' U R U2 R' U R U2 R' U' R U' R'",
)

_ZBLL_ALGS: tuple[str, ...] = (
    "R U' R U R U R U' R' U' R2",
    "R2 U R U R' U' R' U' R' U R'",
    "R2 U2 R U2 R2 U2 R2 U2 R U2 R2",
    "R' U' R U' R U R U' R' U R U R2 U' R'",
    "R U R' U' R' F R2 U' R' U' R U R' F'",
    "R U R' F' R U R' U' R' F R2 U' R'",
    "R U' R' U' R U R D R' U' R D' R' U2 R'",
    "R' U2 R U2 R' F R U R' U' R' F' R2",
    "R U R' U R U2 R'",
    "R U2 R' U' R U' R'",
    "R U2 R2 U' R2 U' R2 U2 R",
    "R U R' U R U' R' U R U2 R'",
    "R2 D R' U2 R D' R' U2 R'",
    "R2 D' R U2 R' D R U2 R",
    "R U R' U R U2 R' U R U2 R' U' R U' R'",
    "R U2 R' U' R U' R' U' R U R' U R U2 R'",
    "R U R' U R U' R' U R U' R' U R U2 R'",
    "F R' F' L F R F' L'",
    "R' U2 R U R' U R U' R U R' U R U2 R'",
    "R U R' U R U2 R' U' R U R' U R U2 R'",
    "R' U' R U' R' U2 R U R U2 R' U' R U' R'",
    "R U2 R' U' R U' R' U2 R U R' U R U2 R'",
    "R2 D R' U R D' R2 U R U2 R'",
    "R2 D' R U' R' D R2 U' R' U2 R",
)


def _uniform(algs: tuple[str, ...]) -> tuple[tuple[str, float], ...]:
    """Attach uniform unit weights to an algorithm pool."""
    return tuple((alg, 1.0) for alg in algs)


def _make_intermediate(name: str, dfr_offset: int = 0) -> IntermediateStateSpec:
    """Build an IntermediateStateSpec over all 10 active pieces."""
    pieces: dict[str, PieceSpec] = {
        corner: PieceSpec(
            piece=corner,
            perm="solved",
            orient_offset=(dfr_offset if corner == "DFR" else 0),
        )
        for corner in ACTIVE_CORNERS
    }
    for edge in ACTIVE_EDGES:
        pieces[edge] = PieceSpec(piece=edge, perm="solved", orient_offset=0)
    return IntermediateStateSpec(name=name, pieces=pieces)


def _baseline_definitions() -> list[tuple[MethodSpec, tuple[StepInput, ...]]]:
    """Return ordered (MethodSpec, steps) pairs for the 5 calibration baselines."""
    return [
        (
            MethodSpec(
                name="Vanilla ZZ-CT",
                intermediate=_make_intermediate("vanilla_tsle", 0),
                step1_alg_count=104,
                step2_alg_count=93,
                looks=2,
                skip_rate=1 / 93,
                notes="TSLE (104) + TTLL (93), DFR orient_offset=0",
            ),
            (
                StepInput(name="TSLE", weighted_algs=_uniform(_TSLE_ALGS), alg_count=104, non_zero_offsets=0),
                StepInput(name="TTLL", weighted_algs=_uniform(_TTLL_ALGS), alg_count=93, non_zero_offsets=0),
            ),
        ),
        (
            MethodSpec(
                name="Twisted ZZ-CT",
                intermediate=_make_intermediate("twisted_tsle", 2),
                step1_alg_count=104,
                step2_alg_count=93,
                looks=2,
                skip_rate=1 / 93,
                notes="Twisted TSLE (104) + Twisted TTLL (93), DFR orient_offset=2 CCW",
            ),
            (
                StepInput(
                    name="Twisted TSLE",
                    weighted_algs=_uniform(_TWISTED_TSLE_ALGS),
                    alg_count=104,
                    non_zero_offsets=1,
                ),
                StepInput(
                    name="Twisted TTLL",
                    weighted_algs=_uniform(_TWISTED_TTLL_ALGS),
                    alg_count=93,
                    non_zero_offsets=0,
                ),
            ),
        ),
        (
            MethodSpec(
                name="Insert + OCLL + PLL",
                intermediate=None,
                step1_alg_count=7,
                step2_alg_count=21,
                looks=3,
                skip_rate=1 / 72,
                notes="Intuitive FR insert + 7 OCLL + 21 PLL",
            ),
            (
                StepInput(
                    name="FR Insert",
                    weighted_algs=_uniform(_FR_INSERT_ALGS),
                    alg_count=0,
                    non_zero_offsets=0,
                ),
                StepInput(name="OCLL", weighted_algs=_uniform(_OCLL_ALGS), alg_count=7, non_zero_offsets=0),
                StepInput(name="PLL", weighted_algs=_uniform(_PLL_ALGS), alg_count=21, non_zero_offsets=0),
            ),
        ),
        (
            MethodSpec(
                name="WV + PLL",
                intermediate=None,
                step1_alg_count=27,
                step2_alg_count=21,
                looks=2,
                skip_rate=1 / 72,
                notes="27 WV + 21 PLL",
            ),
            (
                StepInput(name="WV", weighted_algs=_uniform(_WV_ALGS), alg_count=27, non_zero_offsets=0),
                StepInput(name="PLL", weighted_algs=_uniform(_PLL_ALGS), alg_count=21, non_zero_offsets=0),
            ),
        ),
        (
            MethodSpec(
                name="ZZ-A (Insert + ZBLL)",
                intermediate=None,
                step1_alg_count=0,
                step2_alg_count=493,
                looks=2,
                skip_rate=1 / 493,
                notes="Intuitive FR insert + 493 ZBLL",
            ),
            (
                StepInput(
                    name="FR Insert",
                    weighted_algs=_uniform(_FR_INSERT_ALGS),
                    alg_count=0,
                    non_zero_offsets=0,
                ),
                StepInput(name="ZBLL", weighted_algs=_uniform(_ZBLL_ALGS), alg_count=493, non_zero_offsets=0),
            ),
        ),
    ]


def run_baselines(config: EvaluatorConfig | None = None) -> dict[str, EvaluationReport]:
    """Evaluate all 5 calibration baseline methods under the given config."""
    cfg = config if config is not None else EvaluatorConfig(alg_budget=200)
    reports: dict[str, EvaluationReport] = {}
    for spec, steps in _baseline_definitions():
        reports[spec.name] = evaluate_method(spec, steps, cfg)
    return reports


def _pareto_frontier(reports: dict[str, EvaluationReport]) -> set[str]:
    """Return names of non-dominated methods over (n_algs, total_cost)."""
    frontier: set[str] = set()
    items = list(reports.items())
    for name_b, b in items:
        dominated = False
        for name_a, a in items:
            if name_a == name_b:
                continue
            if (
                a.n_algs <= b.n_algs
                and a.total_cost <= b.total_cost
                and (a.n_algs < b.n_algs or a.total_cost < b.total_cost)
            ):
                dominated = True
                break
        if not dominated:
            frontier.add(name_b)
    return frontier


def verify_baseline_ordering(
    config: EvaluatorConfig | None = None,
) -> tuple[bool, list[str]]:
    """Verify the 3 calibration ordering invariants across the 5 baselines."""
    cfg = config if config is not None else EvaluatorConfig(alg_budget=200)
    free_cfg = EvaluatorConfig(
        c_look=cfg.c_look,
        lambda_rec=cfg.lambda_rec,
        lambda_alg=0.0,
        alg_budget=cfg.alg_budget,
        mcc_weights=cfg.mcc_weights,
        rec_weights=cfg.rec_weights,
    )

    reports = run_baselines(cfg)
    free_reports = run_baselines(free_cfg)
    messages: list[str] = []
    all_ok = True

    twisted = reports["Twisted ZZ-CT"]
    vanilla = reports["Vanilla ZZ-CT"]
    inv1 = twisted.total_cost < vanilla.total_cost
    all_ok = all_ok and inv1
    messages.append(
        f"{'PASS' if inv1 else 'FAIL'}: Twisted ZZ-CT ({twisted.total_cost:.2f}) "
        f"< Vanilla ZZ-CT ({vanilla.total_cost:.2f}) at alg_budget={cfg.alg_budget}"
    )

    zza_free = free_reports["ZZ-A (Insert + ZBLL)"]
    ins_free = free_reports["Insert + OCLL + PLL"]
    inv2 = zza_free.total_cost < ins_free.total_cost
    all_ok = all_ok and inv2
    messages.append(
        f"{'PASS' if inv2 else 'FAIL'}: ZZ-A (Insert + ZBLL) ({zza_free.total_cost:.2f}) "
        f"< Insert + OCLL + PLL ({ins_free.total_cost:.2f}) at lambda_alg=0.0"
    )

    frontier = _pareto_frontier(reports)
    inv3_twisted = "Twisted ZZ-CT" in frontier
    inv3_low_alg = bool(frontier & {"Insert + OCLL + PLL", "WV + PLL"})
    inv3_dom = (
        twisted.n_algs <= vanilla.n_algs and twisted.total_cost < vanilla.total_cost
    )
    inv3 = inv3_twisted and inv3_low_alg and inv3_dom
    all_ok = all_ok and inv3
    messages.append(
        f"{'PASS' if inv3 else 'FAIL'}: Pareto frontier={sorted(frontier)} "
        f"(Twisted in frontier={inv3_twisted}, low-alg in frontier={inv3_low_alg}, "
        f"Twisted dominates Vanilla={inv3_dom})"
    )

    return all_ok, messages


def main() -> int:
    """Run the 4-baseline calibration suite and print summary table + invariant checks."""
    cfg = EvaluatorConfig(alg_budget=200)
    free_cfg = EvaluatorConfig(
        c_look=cfg.c_look,
        lambda_rec=cfg.lambda_rec,
        lambda_alg=0.0,
        alg_budget=cfg.alg_budget,
        mcc_weights=cfg.mcc_weights,
        rec_weights=cfg.rec_weights,
    )

    reports = run_baselines(cfg)
    free_reports = run_baselines(free_cfg)
    ok, messages = verify_baseline_ordering(cfg)
    looks_by_name = {spec.name: spec.looks for spec, _ in _baseline_definitions()}

    print("| Method | Looks | Algs | E[MCC] | Rec | J(B=200) | J(free) |")
    print("| :--- | ---: | ---: | ---: | ---: | ---: | ---: |")
    for name, report in reports.items():
        looks = looks_by_name[name]
        e_mcc = report.e_mcc_total
        rec = report.rec_total
        j_free = free_reports[name].total_cost
        print(
            f"| {name} | {looks} | {report.n_algs} | {e_mcc:.2f} | "
            f"{rec:.2f} | {report.total_cost:.2f} | {j_free:.2f} |"
        )

    for msg in messages:
        print(msg)

    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
