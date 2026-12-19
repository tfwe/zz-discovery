from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
import re

_MOVE_RE = re.compile(r"^[RUFDLBruMSxyz](?:['2])?$")

_ROTATION_FACES = frozenset({"x", "y", "z"})

_WRIST_TABLE: dict[tuple[str, str], tuple[tuple[str, bool, str, str], ...]] = {
    ("R", ""): (("R", False, "home", "up"), ("R", False, "down", "home")),
    ("R", "'"): (("R", False, "home", "down"), ("R", False, "up", "home")),
    ("R", "2"): (
        ("R", False, "home", "home"),
        ("R", False, "up", "down"),
        ("R", False, "down", "up"),
    ),
    ("r", ""): (("R", False, "home", "up"), ("R", False, "down", "home")),
    ("r", "'"): (("R", False, "home", "down"), ("R", False, "up", "home")),
    ("r", "2"): (
        ("R", False, "home", "home"),
        ("R", False, "up", "down"),
        ("R", False, "down", "up"),
    ),
    ("L", ""): (("L", False, "home", "down"), ("L", False, "up", "home")),
    ("L", "'"): (("L", False, "home", "up"), ("L", False, "down", "home")),
    ("L", "2"): (
        ("L", False, "home", "home"),
        ("L", False, "up", "down"),
        ("L", False, "down", "up"),
    ),
    ("U", ""): (("R", True, "home", "home"), ("R", True, "up", "up")),
    ("U", "'"): (("L", True, "home", "home"), ("L", True, "up", "up")),
    ("U", "2"): (
        ("R", True, "home", "home"),
        ("R", True, "up", "up"),
        ("L", True, "home", "home"),
        ("L", True, "up", "up"),
    ),
    ("D", ""): (("L", True, "home", "home"), ("L", True, "down", "down")),
    ("D", "'"): (("R", True, "home", "home"), ("R", True, "down", "down")),
    ("D", "2"): (
        ("L", True, "home", "home"),
        ("L", True, "down", "down"),
        ("R", True, "home", "home"),
        ("R", True, "down", "down"),
    ),
    ("u", ""): (("R", False, "home", "home"),),
    ("u", "'"): (("L", False, "home", "home"),),
    ("u", "2"): (("R", False, "home", "home"), ("L", False, "home", "home")),
    ("F", ""): (("R", True, "home", "home"),),
    ("F", "'"): (("L", True, "home", "home"), ("R", True, "home", "home")),
    ("F", "2"): (("R", False, "home", "home"), ("L", False, "home", "home")),
    ("B", ""): (("R", False, "down", "down"), ("L", False, "down", "down")),
    ("B", "'"): (("R", False, "down", "down"), ("L", False, "down", "down")),
    ("B", "2"): (("R", False, "down", "down"), ("L", False, "down", "down")),
    ("M", ""): (("L", False, "home", "home"), ("R", False, "home", "home")),
    ("M", "'"): (("L", True, "home", "home"), ("R", True, "home", "home")),
    ("M", "2"): (("L", True, "home", "home"), ("R", True, "home", "home")),
    ("S", ""): (("R", False, "home", "home"), ("L", False, "home", "home")),
    ("S", "'"): (("R", False, "home", "home"), ("L", False, "home", "home")),
    ("S", "2"): (("R", False, "home", "home"), ("L", False, "home", "home")),
}


def parse_alg(alg: str) -> list[str]:
    """Split and validate a cube algorithm string into move tokens."""
    tokens = alg.split()
    for tok in tokens:
        if not _MOVE_RE.match(tok):
            raise ValueError(f"Invalid move token: {tok!r}")
    return tokens


def _default_face_weights() -> dict[str, float]:
    """Return the default per-face ergonomic weights."""
    return {
        "R": 1.0,
        "U": 0.9,
        "D": 1.05,
        "F": 1.25,
        "r": 1.2,
        "u": 1.2,
        "M": 1.25,
        "L": 1.4,
        "B": 1.65,
        "S": 1.55,
        "x": 1.0,
        "y": 1.0,
        "z": 1.0,
    }


@dataclass(frozen=True)
class MCCWeights:
    """Configuration weights for Move-Count-Cost (MCC) scoring."""

    base_move_cost: float = 1.0
    flick_bonus: float = 0.1
    double_turn_mult: float = 1.45
    regrip_penalty: float = 0.55
    rotation_penalty: float = 1.1
    overwork_penalty: float = 0.35
    face_weights: dict[str, float] = field(default_factory=_default_face_weights)


@dataclass(frozen=True)
class MCCBreakdown:
    """Detailed MCC ergonomic score breakdown for a move sequence."""

    moves: tuple[str, ...]
    total_cost: float
    regrips: int
    rotations: int
    overwork_count: int
    move_costs: tuple[float, ...]


_State = tuple[str, str, str, bool]
_DPEntry = tuple[float, int, int, int]
_BackPtr = tuple[_State, float]


def score_alg_mcc(alg: str, weights: MCCWeights | None = None) -> MCCBreakdown:
    """Score a move sequence using dynamic programming over wrist/hand states."""
    tokens = parse_alg(alg)
    if not tokens:
        return MCCBreakdown(
            moves=(),
            total_cost=0.0,
            regrips=0,
            rotations=0,
            overwork_count=0,
            move_costs=(),
        )

    w = weights if weights is not None else MCCWeights()
    start_state: _State = ("home", "home", "none", False)
    dp: dict[_State, _DPEntry] = {start_state: (0.0, 0, 0, 0)}
    backptrs: list[dict[_State, _BackPtr]] = []

    for tok in tokens:
        face = tok[0]
        mod = tok[1:]
        mult = w.double_turn_mult if mod == "2" else 1.0

        next_dp: dict[_State, _DPEntry] = {}
        step_back: dict[_State, _BackPtr] = {}

        if face in _ROTATION_FACES:
            step_cost = w.rotation_penalty * mult
            next_state: _State = ("home", "home", "both", False)
            for state, (cost, regrips, rotations, overwork) in dp.items():
                cand_entry: _DPEntry = (
                    cost + step_cost,
                    regrips,
                    rotations + 1,
                    overwork,
                )
                prev_best = next_dp.get(next_state)
                if prev_best is None or cand_entry < prev_best:
                    next_dp[next_state] = cand_entry
                    step_back[next_state] = (state, step_cost)
        else:
            transitions = _WRIST_TABLE[(face, mod)]
            face_weight = w.face_weights.get(face, 1.3)
            for state, (cost, regrips, rotations, overwork) in dp.items():
                left_wrist, right_wrist, last_hand, last_was_flick = state
                for hand, is_flick, req_wrist, next_wrist in transitions:
                    base_cost = max(
                        0.0,
                        w.base_move_cost * face_weight * mult
                        - (w.flick_bonus if is_flick else 0.0),
                    )
                    cur_wrist = left_wrist if hand == "L" else right_wrist
                    add_regrip = 1 if cur_wrist != req_wrist else 0
                    add_overwork = (
                        1
                        if hand in {"L", "R"}
                        and hand == last_hand
                        and is_flick
                        and last_was_flick
                        else 0
                    )
                    step_cost = (
                        base_cost
                        + (w.regrip_penalty if add_regrip else 0.0)
                        + (w.overwork_penalty if add_overwork else 0.0)
                    )
                    next_left = next_wrist if hand == "L" else left_wrist
                    next_right = next_wrist if hand == "R" else right_wrist
                    cand_state: _State = (next_left, next_right, hand, is_flick)
                    cand_entry = (
                        cost + step_cost,
                        regrips + add_regrip,
                        rotations,
                        overwork + add_overwork,
                    )
                    prev_best = next_dp.get(cand_state)
                    if prev_best is None or cand_entry < prev_best:
                        next_dp[cand_state] = cand_entry
                        step_back[cand_state] = (state, step_cost)

        dp = next_dp
        backptrs.append(step_back)

    best_state = min(dp, key=dp.__getitem__)
    total_cost, regrips, rotations, overwork_count = dp[best_state]

    reversed_costs: list[float] = []
    cur_state = best_state
    for step_back in reversed(backptrs):
        prev_state, step_cost = step_back[cur_state]
        reversed_costs.append(step_cost)
        cur_state = prev_state
    reversed_costs.reverse()

    return MCCBreakdown(
        moves=tuple(tokens),
        total_cost=total_cost,
        regrips=regrips,
        rotations=rotations,
        overwork_count=overwork_count,
        move_costs=tuple(reversed_costs),
    )


def expected_mcc(
    weighted_algs: Sequence[tuple[str, float]],
    weights: MCCWeights | None = None,
) -> float:
    """Compute the normalized probability-weighted MCC score over algorithms."""
    if not weighted_algs:
        raise ValueError("weighted_algs must not be empty")

    total_weight = 0.0
    for _, prob in weighted_algs:
        if prob < 0.0:
            raise ValueError(f"Weight must be non-negative, got {prob}")
        total_weight += prob

    if total_weight <= 0.0:
        raise ValueError(f"Total weight must be positive, got {total_weight}")

    weighted_sum = sum(
        score_alg_mcc(alg, weights).total_cost * prob
        for alg, prob in weighted_algs
    )
    return weighted_sum / total_weight
