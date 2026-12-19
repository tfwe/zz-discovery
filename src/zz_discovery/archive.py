"""MAP-Elites archive over (algorithm count, skip rate) for discovered methods."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import random
from typing import Any

from .evaluator import EvaluationReport
from .recognition import RecognitionBreakdown
from .spec import IntermediateStateSpec


def _is_strict_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _evaluation_report_from_dict(data: dict[str, Any]) -> EvaluationReport:
    if not isinstance(data, dict):
        raise ValueError("report data must be a dict")
    rec_items = data.get("rec_breakdowns", [])
    if not isinstance(rec_items, list):
        raise ValueError("rec_breakdowns must be a list")
    rec_breakdowns = tuple(
        RecognitionBreakdown(
            v_blind=float(item["v_blind"]),
            k_min=int(item["k_min"]),
            t_offset=float(item["t_offset"]),
            total_score=float(item["total_score"]),
            collision_groups=int(item["collision_groups"]),
            t_cp=float(item.get("t_cp", 0.0)),
        )
        for item in rec_items
    )
    raw_bottlenecks = data.get("bottlenecks", [])
    if not isinstance(raw_bottlenecks, list):
        raise ValueError("bottlenecks must be a list")
    bottlenecks = tuple(
        (str(pair[0]), float(pair[1])) for pair in raw_bottlenecks
    )
    return EvaluationReport(
        method_name=str(data["method_name"]),
        e_mcc_steps=tuple(float(x) for x in data["e_mcc_steps"]),
        e_mcc_total=float(data["e_mcc_total"]),
        look_cost=float(data["look_cost"]),
        rec_breakdowns=rec_breakdowns,
        rec_total=float(data["rec_total"]),
        n_algs=int(data["n_algs"]),
        alg_penalty=float(data["alg_penalty"]),
        total_cost=float(data["total_cost"]),
        skip_rate=float(data["skip_rate"]),
        bottlenecks=bottlenecks,
    )


def _find_bin(value: float, edges: tuple[float | int, ...]) -> int | None:
    if value < edges[0] or value > edges[-1]:
        return None
    last_bin = len(edges) - 2
    for idx in range(last_bin + 1):
        lo = edges[idx]
        hi = edges[idx + 1]
        if idx == last_bin:
            if lo <= value <= hi:
                return idx
        elif lo <= value < hi:
            return idx
    return None


@dataclass(frozen=True)
class ArchiveConfig:
    """Bin edges and coverage guard for the MAP-Elites grid."""

    alg_bins: tuple[int, ...] = (0, 50, 100, 150, 200, 220)
    skip_bins: tuple[float, ...] = (0.0, 0.002, 0.005, 0.01, 0.02, 1.0)
    min_required_coverage: float = 1.0

    def __post_init__(self) -> None:
        if len(self.alg_bins) < 2:
            raise ValueError("alg_bins must contain at least 2 bin edges")
        for i in range(len(self.alg_bins) - 1):
            if self.alg_bins[i] >= self.alg_bins[i + 1]:
                raise ValueError("alg_bins must be strictly ascending")
        if len(self.skip_bins) < 2:
            raise ValueError("skip_bins must contain at least 2 bin edges")
        for i in range(len(self.skip_bins) - 1):
            if self.skip_bins[i] >= self.skip_bins[i + 1]:
                raise ValueError("skip_bins must be strictly ascending")
        if not _is_strict_number(self.min_required_coverage) or not (
            0.0 <= self.min_required_coverage <= 1.0
        ):
            raise ValueError("min_required_coverage must be in [0.0, 1.0]")

    def to_dict(self) -> dict[str, Any]:
        return {
            "alg_bins": list(self.alg_bins),
            "skip_bins": list(self.skip_bins),
            "min_required_coverage": float(self.min_required_coverage),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ArchiveConfig:
        if not isinstance(data, dict):
            raise ValueError("ArchiveConfig data must be a dict")
        return cls(
            alg_bins=tuple(int(x) for x in data.get("alg_bins", (0, 50, 100, 150, 200, 220))),
            skip_bins=tuple(
                float(x) for x in data.get("skip_bins", (0.0, 0.002, 0.005, 0.01, 0.02, 1.0))
            ),
            min_required_coverage=float(data.get("min_required_coverage", 1.0)),
        )


@dataclass(frozen=True)
class ArchiveEntry:
    """Single elite record stored in a MAP-Elites cell."""

    spec: IntermediateStateSpec
    spec_hash: str
    report: EvaluationReport
    generation: int
    parent_name: str | None
    mutation_op: str
    solve_coverage: float
    step1_skip_rate: float
    step2_skip_rate: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "spec": self.spec.to_dict(),
            "spec_hash": self.spec_hash,
            "report": self.report.to_dict(),
            "generation": self.generation,
            "parent_name": self.parent_name,
            "mutation_op": self.mutation_op,
            "solve_coverage": float(self.solve_coverage),
            "step1_skip_rate": float(self.step1_skip_rate),
            "step2_skip_rate": float(self.step2_skip_rate),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ArchiveEntry:
        if not isinstance(data, dict):
            raise ValueError("ArchiveEntry data must be a dict")
        parent_name = data.get("parent_name")
        if parent_name is not None and not isinstance(parent_name, str):
            raise ValueError("parent_name must be a string or None")
        return cls(
            spec=IntermediateStateSpec.from_dict(data["spec"]),
            spec_hash=str(data["spec_hash"]),
            report=_evaluation_report_from_dict(data["report"]),
            generation=int(data["generation"]),
            parent_name=parent_name,
            mutation_op=str(data["mutation_op"]),
            solve_coverage=float(data["solve_coverage"]),
            step1_skip_rate=float(data["step1_skip_rate"]),
            step2_skip_rate=float(data["step2_skip_rate"]),
        )


class MapElitesArchive:
    """2D MAP-Elites archive indexed by (alg_count_bin, skip_rate_bin)."""

    def __init__(self, config: ArchiveConfig | None = None) -> None:
        self.config = config if config is not None else ArchiveConfig()
        self._cells: dict[tuple[int, int], ArchiveEntry] = {}

    def __len__(self) -> int:
        return len(self._cells)

    def bin_for(self, n_algs: int, skip_rate: float) -> tuple[int, int] | None:
        """Return the (alg_bin, skip_bin) cell coordinates, or None if out of bounds."""
        if isinstance(n_algs, bool) or n_algs < 0:
            return None
        alg_idx = _find_bin(n_algs, self.config.alg_bins)
        if alg_idx is None:
            return None
        skip_idx = _find_bin(skip_rate, self.config.skip_bins)
        if skip_idx is None:
            return None
        return (alg_idx, skip_idx)

    def insert(self, entry: ArchiveEntry) -> bool:
        """Attempt to insert an entry into its cell, enforcing coverage and dominance."""
        if entry.solve_coverage < self.config.min_required_coverage:
            return False
        cell = self.bin_for(entry.report.n_algs, entry.report.skip_rate)
        if cell is None:
            return False
        existing = self._cells.get(cell)
        if existing is None or entry.report.total_cost < existing.report.total_cost:
            self._cells[cell] = entry
            return True
        return False

    def elites(self) -> list[ArchiveEntry]:
        """Return all occupied cell elites sorted by total cost ascending."""
        return sorted(
            self._cells.values(),
            key=lambda e: (e.report.total_cost, e.report.n_algs, e.spec.name),
        )

    def pareto_frontier(self, *, max_algs: int | None = None) -> list[ArchiveEntry]:
        """Return non-dominated elites over (n_algs, total_cost), sorted by n_algs asc."""
        entries = (
            [e for e in self._cells.values() if e.report.n_algs <= max_algs]
            if max_algs is not None
            else list(self._cells.values())
        )
        frontier: list[ArchiveEntry] = []
        for candidate in entries:
            dominated = False
            for other in entries:
                if other is candidate:
                    continue
                if (
                    other.report.n_algs <= candidate.report.n_algs
                    and other.report.total_cost <= candidate.report.total_cost
                    and (
                        other.report.n_algs < candidate.report.n_algs
                        or other.report.total_cost < candidate.report.total_cost
                    )
                ):
                    dominated = True
                    break
            if not dominated:
                frontier.append(candidate)
        frontier.sort(key=lambda e: (e.report.n_algs, e.report.total_cost, e.spec.name))
        return frontier

    def sample_parent(self, rng: random.Random) -> ArchiveEntry:
        """Uniformly sample an elite from occupied cells."""
        if not self._cells:
            raise ValueError("Cannot sample parent from an empty archive")
        keys = sorted(self._cells.keys())
        return self._cells[rng.choice(keys)]

    def save_json(self, path: Path) -> None:
        """Persist archive configuration and cell elites to UTF-8 LF JSON."""
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "config": self.config.to_dict(),
            "entries": [
                {
                    "cell": [cell[0], cell[1]],
                    "entry": self._cells[cell].to_dict(),
                }
                for cell in sorted(self._cells.keys())
            ],
        }
        target.write_text(
            json.dumps(payload, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
            newline="\n",
        )

    @classmethod
    def load_json(cls, path: Path) -> MapElitesArchive:
        """Load a previously saved MapElitesArchive from JSON."""
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("Archive JSON root must be a dict")
        config = ArchiveConfig.from_dict(raw["config"])
        archive = cls(config=config)
        for item in raw.get("entries", []):
            cell_raw = item["cell"]
            cell = (int(cell_raw[0]), int(cell_raw[1]))
            entry = ArchiveEntry.from_dict(item["entry"])
            archive._cells[cell] = entry
        return archive

    def summary_markdown(self, max_algs_filter: int | None = None) -> str:
        """Render a compact Markdown summary table plus Pareto frontier section."""
        lines = [
            "| Rank | Name | Algs | Skip | E[MCC] | Rec | J | Mutation | Gen |",
            "| ---: | :--- | ---: | ---: | ---: | ---: | ---: | :--- | ---: |",
        ]
        all_elites = self.elites()
        for rank, entry in enumerate(all_elites, start=1):
            r = entry.report
            lines.append(
                f"| {rank} | {entry.spec.name} | {r.n_algs} | {r.skip_rate:.5f} | "
                f"{r.e_mcc_total:.2f} | {r.rec_total:.2f} | {r.total_cost:.2f} | "
                f"{entry.mutation_op} | {entry.generation} |"
            )

        lines.append("")
        lines.append("### Pareto Frontier")
        lines.append("")
        lines.append("| Rank | Name | Algs | Skip | E[MCC] | Rec | J | Mutation | Gen |")
        lines.append("| ---: | :--- | ---: | ---: | ---: | ---: | ---: | :--- | ---: |")
        for rank, entry in enumerate(self.pareto_frontier(), start=1):
            r = entry.report
            lines.append(
                f"| {rank} | {entry.spec.name} | {r.n_algs} | {r.skip_rate:.5f} | "
                f"{r.e_mcc_total:.2f} | {r.rec_total:.2f} | {r.total_cost:.2f} | "
                f"{entry.mutation_op} | {entry.generation} |"
            )

        if max_algs_filter is not None and any(
            e.report.n_algs > max_algs_filter for e in all_elites
        ):
            lines.append("")
            lines.append(
                f"### Budget-Constrained Pareto Frontier (<= {max_algs_filter} algs)"
            )
            lines.append("")
            lines.append("| Rank | Name | Algs | Skip | E[MCC] | Rec | J | Mutation | Gen |")
            lines.append("| ---: | :--- | ---: | ---: | ---: | ---: | ---: | :--- | ---: |")
            for rank, entry in enumerate(
                self.pareto_frontier(max_algs=max_algs_filter), start=1
            ):
                r = entry.report
                lines.append(
                    f"| {rank} | {entry.spec.name} | {r.n_algs} | {r.skip_rate:.5f} | "
                    f"{r.e_mcc_total:.2f} | {r.rec_total:.2f} | {r.total_cost:.2f} | "
                    f"{entry.mutation_op} | {entry.generation} |"
                )
        return "\n".join(lines)
