from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
import re

_MOVE_RE = re.compile(r"^[RUFDLB](?:['2])?$")
_ALG_MOVE_RE = re.compile(r"^[RUFDLBr](?:['2])?$")
_X_ROT_FACE_MAP: tuple[dict[str, str], ...] = (
    {"U": "U", "D": "D", "R": "R", "L": "L", "F": "F", "B": "B"},
    {"U": "F", "D": "B", "R": "R", "L": "L", "F": "D", "B": "U"},
    {"U": "D", "D": "U", "R": "R", "L": "L", "F": "B", "B": "F"},
    {"U": "B", "D": "F", "R": "R", "L": "L", "F": "U", "B": "D"},
)

CORNER_STICKERS: tuple[tuple[str, str, str], ...] = (
    ("U", "R", "F"),  # 0: UFR
    ("U", "F", "L"),  # 1: UFL
    ("U", "L", "B"),  # 2: UBL
    ("U", "B", "R"),  # 3: UBR
    ("D", "F", "R"),  # 4: DFR
    ("D", "L", "F"),  # 5: DFL
    ("D", "B", "L"),  # 6: DBL
    ("D", "R", "B"),  # 7: DBR
)

EDGE_STICKERS: tuple[tuple[str, str], ...] = (
    ("U", "F"),  # 0: UF
    ("U", "L"),  # 1: UL
    ("U", "B"),  # 2: UB
    ("U", "R"),  # 3: UR
    ("F", "R"),  # 4: FR
    ("F", "L"),  # 5: FL
    ("B", "L"),  # 6: BL
    ("B", "R"),  # 7: BR
    ("D", "F"),  # 8: DF
    ("D", "L"),  # 9: DL
    ("D", "B"),  # 10: DB
    ("D", "R"),  # 11: DR
)

_CORNER_MOVES: dict[str, tuple[tuple[int, int, int], ...]] = {
    "U": ((1, 0, 0), (2, 1, 0), (3, 2, 0), (0, 3, 0)),
    "D": ((7, 4, 0), (6, 7, 0), (5, 6, 0), (4, 5, 0)),
    "R": ((0, 4, 2), (3, 0, 1), (7, 3, 2), (4, 7, 1)),
    "L": ((1, 2, 1), (5, 1, 2), (6, 5, 1), (2, 6, 2)),
    "F": ((0, 1, 1), (4, 0, 2), (5, 4, 1), (1, 5, 2)),
    "B": ((2, 3, 1), (6, 2, 2), (7, 6, 1), (3, 7, 2)),
}

_EDGE_MOVES: dict[str, tuple[tuple[int, int, int], ...]] = {
    "U": ((1, 0, 0), (2, 1, 0), (3, 2, 0), (0, 3, 0)),
    "D": ((11, 8, 0), (10, 11, 0), (9, 10, 0), (8, 9, 0)),
    "R": ((3, 4, 0), (7, 3, 0), (11, 7, 0), (4, 11, 0)),
    "L": ((1, 6, 0), (5, 1, 0), (9, 5, 0), (6, 9, 0)),
    "F": ((4, 0, 1), (8, 4, 1), (5, 8, 1), (0, 5, 1)),
    "B": ((6, 2, 1), (10, 6, 1), (7, 10, 1), (2, 7, 1)),
}

_VISIBLE_CORNER_INDICES: tuple[tuple[int, tuple[int, ...]], ...] = (
    (0, (0, 1, 2)),  # UFR
    (1, (0, 1)),     # UFL
    (2, (0,)),       # UBL
    (3, (0, 2)),     # UBR
    (4, (1, 2)),     # DFR
)

_VISIBLE_EDGE_INDICES: tuple[tuple[int, tuple[int, ...]], ...] = (
    (0, (0, 1)),  # UF
    (1, (0,)),    # UL
    (2, (0,)),    # UB
    (3, (0, 1)),  # UR
    (4, (0, 1)),  # FR
)

_MODIFIER_TURNS: dict[str, int] = {
    "": 1,
    "2": 2,
    "'": 3,
}


def _validate_move(token: str) -> tuple[str, int]:
    """Validate a single move token and return (face, quarter_turns_cw)."""
    if not _MOVE_RE.fullmatch(token):
        raise ValueError(f"Invalid move token: {token!r}")
    return token[0], _MODIFIER_TURNS[token[1:]]


def inverse_alg(alg: str) -> str:
    """Return the exact group-inverse algorithm string for a whitespace-separated alg."""
    tokens = alg.split()
    if not tokens:
        return ""
    inverted: list[str] = []
    for token in reversed(tokens):
        if not _ALG_MOVE_RE.fullmatch(token):
            raise ValueError(f"Invalid move token: {token!r}")
        face = token[0]
        mod = token[1:]
        if mod == "":
            inverted.append(f"{face}'")
        elif mod == "'":
            inverted.append(face)
        else:
            inverted.append(token)
    return " ".join(inverted)


@dataclass(frozen=True)
class Cube5c5e:
    """5-corner / 5-edge UFR cubie projection backed by a full 3x3 cube state."""

    cp: tuple[int, ...]
    co: tuple[int, ...]
    ep: tuple[int, ...]
    eo: tuple[int, ...]
    _cp_rest: tuple[int, ...] = (5, 6, 7)
    _co_rest: tuple[int, ...] = (0, 0, 0)
    _ep_rest: tuple[int, ...] = (5, 6, 7, 8, 9, 10, 11)
    _eo_rest: tuple[int, ...] = (0, 0, 0, 0, 0, 0, 0)

    def __post_init__(self) -> None:
        if len(self.cp) != 5 or len(self.co) != 5:
            raise ValueError("cp and co must have length 5")
        if len(self.ep) != 5 or len(self.eo) != 5:
            raise ValueError("ep and eo must have length 5")
        if len(self._cp_rest) != 3 or len(self._co_rest) != 3:
            raise ValueError("_cp_rest and _co_rest must have length 3")
        if len(self._ep_rest) != 7 or len(self._eo_rest) != 7:
            raise ValueError("_ep_rest and _eo_rest must have length 7")

    @classmethod
    def solved(cls) -> Cube5c5e:
        """Return the solved 3x3 state in 5c/5e representation."""
        return cls(
            cp=(0, 1, 2, 3, 4),
            co=(0, 0, 0, 0, 0),
            ep=(0, 1, 2, 3, 4),
            eo=(0, 0, 0, 0, 0),
        )

    def apply_move(self, move: str) -> Cube5c5e:
        """Apply a single base/quarter/half turn move and return the resulting state."""
        face, turns = _validate_move(move)
        cp = [*self.cp, *self._cp_rest]
        co = [*self.co, *self._co_rest]
        ep = [*self.ep, *self._ep_rest]
        eo = [*self.eo, *self._eo_rest]

        c_transitions = _CORNER_MOVES[face]
        e_transitions = _EDGE_MOVES[face]

        for _ in range(turns):
            next_cp = cp.copy()
            next_co = co.copy()
            for dst, src, delta in c_transitions:
                next_cp[dst] = cp[src]
                next_co[dst] = (co[src] + delta) % 3
            cp, co = next_cp, next_co

            next_ep = ep.copy()
            next_eo = eo.copy()
            for dst, src, delta in e_transitions:
                next_ep[dst] = ep[src]
                next_eo[dst] = (eo[src] + delta) % 2
            ep, eo = next_ep, next_eo

        return Cube5c5e(
            cp=tuple(cp[:5]),
            co=tuple(co[:5]),
            ep=tuple(ep[:5]),
            eo=tuple(eo[:5]),
            _cp_rest=tuple(cp[5:]),
            _co_rest=tuple(co[5:]),
            _ep_rest=tuple(ep[5:]),
            _eo_rest=tuple(eo[5:]),
        )

    def apply_alg(self, alg: str) -> Cube5c5e:
        """Apply a whitespace-separated algorithm string (supports outer faces and balanced wide r)."""
        state = self
        x_rot = 0
        for token in alg.split():
            if not _ALG_MOVE_RE.fullmatch(token):
                raise ValueError(f"Invalid move token: {token!r}")
            face = token[0]
            mod = token[1:]
            if face == "r":
                state = state.apply_move(f"L{mod}")
                x_rot = (x_rot + _MODIFIER_TURNS[mod]) & 3
            else:
                mapped = _X_ROT_FACE_MAP[x_rot][face]
                state = state.apply_move(f"{mapped}{mod}")
        if x_rot != 0:
            raise ValueError(f"Unbalanced wide r rotation in alg (net x_rot={x_rot})")
        return state

    @staticmethod
    def inverse_alg(alg: str) -> str:
        """Return the inverse of a whitespace-separated algorithm string."""
        return inverse_alg(alg)

    @classmethod
    def case_state_for_alg(cls, alg: str) -> Cube5c5e:
        """Return the pre-alg case state that `alg` solves back to solved."""
        return case_state_for_alg(alg)

    def visible_ufr_signature(self) -> tuple[str, ...]:
        """Return the 18 ordered {U, F, R} visible sticker colors for the 5c/5e pieces."""
        stickers: list[str] = []
        for slot, positions in _VISIBLE_CORNER_INDICES:
            piece_stickers = CORNER_STICKERS[self.cp[slot]]
            orient = self.co[slot]
            for k in positions:
                stickers.append(piece_stickers[(k - orient) % 3])
        for slot, positions in _VISIBLE_EDGE_INDICES:
            piece_stickers = EDGE_STICKERS[self.ep[slot]]
            orient = self.eo[slot]
            for k in positions:
                stickers.append(piece_stickers[(k - orient) % 2])
        return tuple(stickers)


def case_state_for_alg(alg: str) -> Cube5c5e:
    """Return the pre-alg case state that `alg` solves back to solved."""
    return Cube5c5e.solved().apply_alg(inverse_alg(alg))


@dataclass(frozen=True)
class RecognitionWeights:
    """Weights for the recognition cost breakdown."""

    w_blind: float = 2.0
    w_kmin: float = 0.15
    w_offset: float = 0.45
    w_cp_unoriented: float = 0.60


@dataclass(frozen=True)
class RecognitionBreakdown:
    """Detailed recognition score breakdown for a set of case states."""

    v_blind: float
    k_min: int
    t_offset: float
    total_score: float
    collision_groups: int
    t_cp: float = 0.0


def _compute_k_min(unique_sigs: list[tuple[str, ...]]) -> int:
    """Greedy minimum sticker subset size distinguishing all unique signatures."""
    if len(unique_sigs) <= 1:
        return 0

    sig_len = len(unique_sigs[0])
    unused_indices = list(range(sig_len))
    buckets: list[list[tuple[str, ...]]] = [unique_sigs]
    chosen = 0

    while unused_indices:
        current_pairs = sum(len(b) * (len(b) - 1) // 2 for b in buckets)
        if current_pairs == 0:
            break

        best_idx: int | None = None
        best_remaining_pairs = current_pairs
        best_next_buckets: list[list[tuple[str, ...]]] = buckets

        for idx in unused_indices:
            next_buckets: list[list[tuple[str, ...]]] = []
            remaining_pairs = 0
            for bucket in buckets:
                if len(bucket) <= 1:
                    continue
                sub_map: dict[str, list[tuple[str, ...]]] = defaultdict(list)
                for sig in bucket:
                    sub_map[sig[idx]].append(sig)
                for sub in sub_map.values():
                    if len(sub) > 1:
                        next_buckets.append(sub)
                        remaining_pairs += len(sub) * (len(sub) - 1) // 2

            if remaining_pairs < best_remaining_pairs:
                best_remaining_pairs = remaining_pairs
                best_idx = idx
                best_next_buckets = next_buckets

        if best_idx is None:
            break

        chosen += 1
        unused_indices.remove(best_idx)
        buckets = best_next_buckets
        if best_remaining_pairs == 0:
            break

    return chosen


def score_recognition(
    case_states: Sequence[Cube5c5e],
    non_zero_offsets: int = 0,
    weights: RecognitionWeights | None = None,
    *,
    cp_through_co: bool = False,
) -> RecognitionBreakdown:
    """Score UFR recognition ambiguity, minimum stickers, offset cost, and CP-through-CO cost."""
    if non_zero_offsets < 0:
        raise ValueError("non_zero_offsets must be >= 0")

    w = weights if weights is not None else RecognitionWeights()
    unique_states = list(dict.fromkeys(case_states))

    groups: dict[tuple[str, ...], list[Cube5c5e]] = defaultdict(list)
    for state in unique_states:
        groups[state.visible_ufr_signature()].append(state)

    collision_groups = sum(1 for g in groups.values() if len(g) > 1)
    if unique_states:
        colliding_states = sum(len(g) for g in groups.values() if len(g) > 1)
        v_blind = colliding_states / len(unique_states)
    else:
        v_blind = 0.0

    k_min = _compute_k_min(list(groups.keys()))
    t_offset = w.w_offset * non_zero_offsets
    t_cp = w.w_cp_unoriented if cp_through_co else 0.0
    total_score = w.w_blind * v_blind + w.w_kmin * k_min + t_offset + t_cp

    return RecognitionBreakdown(
        v_blind=v_blind,
        k_min=k_min,
        t_offset=t_offset,
        total_score=total_score,
        collision_groups=collision_groups,
        t_cp=t_cp,
    )
