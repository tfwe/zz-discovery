from __future__ import annotations

from dataclasses import dataclass
from typing import Any

ACTIVE_CORNERS: tuple[str, ...] = ("UFR", "UFL", "UBL", "UBR", "DFR")
ACTIVE_EDGES: tuple[str, ...] = ("UF", "UL", "UB", "UR", "FR")
PERM_MODES: frozenset[str] = frozenset({"solved", "any", "subset", "ignore"})

_CORNER_SET: frozenset[str] = frozenset(ACTIVE_CORNERS)
_EDGE_SET: frozenset[str] = frozenset(ACTIVE_EDGES)
_ALL_ACTIVE: frozenset[str] = _CORNER_SET | _EDGE_SET

_DEFAULT_GENS: tuple[str, ...] = ("R", "U", "D")
_DEFAULT_ADJUST: tuple[str, ...] = ("", "U", "U'", "U2")


def _is_strict_int(value: Any) -> bool:
    """Return True if value is an int and not a bool."""
    return isinstance(value, int) and not isinstance(value, bool)


def _is_strict_number(value: Any) -> bool:
    """Return True if value is an int or float and not a bool."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _validate_non_empty_str(value: Any, field_name: str) -> None:
    """Raise ValueError unless value is a non-blank string."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")


def _as_tuple_of_str(value: Any, field_name: str) -> tuple[str, ...]:
    """Convert a list or tuple of strings into a tuple[str, ...]."""
    if isinstance(value, (str, bytes)) or not isinstance(value, (list, tuple)):
        raise ValueError(f"{field_name} must be a list or tuple of strings")
    result: list[str] = []
    for item in value:
        if not isinstance(item, str):
            raise ValueError(f"{field_name} elements must be strings")
        result.append(item)
    return tuple(result)


@dataclass(frozen=True)
class PieceSpec:
    """Constraint specification for a single active corner or edge piece."""

    piece: str
    perm: str = "any"
    orient_offset: int | None = 0
    subset: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.piece in _CORNER_SET:
            same_type = _CORNER_SET
            valid_orients = (0, 1, 2)
        elif self.piece in _EDGE_SET:
            same_type = _EDGE_SET
            valid_orients = (0, 1)
        else:
            raise ValueError(f"Unknown active piece: {self.piece!r}")

        if self.perm not in PERM_MODES:
            raise ValueError(f"Invalid perm mode: {self.perm!r}")

        if self.orient_offset is not None and (
            not _is_strict_int(self.orient_offset)
            or self.orient_offset not in valid_orients
        ):
            raise ValueError(
                f"Invalid orient_offset {self.orient_offset!r} for piece {self.piece!r}"
            )

        if not isinstance(self.subset, tuple):
            raise ValueError("subset must be a tuple of piece names")

        for target in self.subset:
            if target not in same_type:
                raise ValueError(
                    f"Invalid subset piece {target!r} for piece {self.piece!r}"
                )

        if self.perm == "subset" and not self.subset:
            raise ValueError("subset must be non-empty when perm == 'subset'")

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a JSON-safe dictionary."""
        return {
            "piece": self.piece,
            "perm": self.perm,
            "orient_offset": self.orient_offset,
            "subset": list(self.subset),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PieceSpec:
        """Deserialize a PieceSpec from a dictionary."""
        if not isinstance(data, dict):
            raise ValueError("PieceSpec data must be a dict")
        raw_subset = data.get("subset", ())
        subset = _as_tuple_of_str(raw_subset, "subset")
        return cls(
            piece=data["piece"],
            perm=data.get("perm", "any"),
            orient_offset=data.get("orient_offset", 0),
            subset=subset,
        )


@dataclass(frozen=True)
class IntermediateStateSpec:
    """Specification of an intermediate state between step 1 and step 2."""

    name: str
    pieces: dict[str, PieceSpec]
    piece_separation: tuple[tuple[str, ...], ...] = ()
    step1_gens: tuple[str, ...] = _DEFAULT_GENS
    step2_gens: tuple[str, ...] = _DEFAULT_GENS
    allowed_pre_adjust: tuple[str, ...] = _DEFAULT_ADJUST
    allowed_post_adjust: tuple[str, ...] = _DEFAULT_ADJUST
    corner_co_multiset: tuple[int, ...] | None = None
    dfr_virtual_twist: int = 0
    u_cp_solved: bool = False

    def __post_init__(self) -> None:
        _validate_non_empty_str(self.name, "name")

        if not isinstance(self.pieces, dict) or set(self.pieces.keys()) != _ALL_ACTIVE:
            raise ValueError(
                "pieces must contain exactly the 10 active pieces with no unknown keys"
            )

        for key, spec in self.pieces.items():
            if not isinstance(spec, PieceSpec) or spec.piece != key:
                raise ValueError(
                    f"pieces[{key!r}] must be a PieceSpec with piece == {key!r}"
                )

        if not isinstance(self.piece_separation, tuple):
            raise ValueError("piece_separation must be a tuple of tuples")
        for group in self.piece_separation:
            if not isinstance(group, tuple):
                raise ValueError("Each group in piece_separation must be a tuple")
            for piece_name in group:
                if piece_name not in _ALL_ACTIVE:
                    raise ValueError(
                        f"Invalid active piece {piece_name!r} in piece_separation"
                    )

        if not _is_strict_int(self.dfr_virtual_twist) or self.dfr_virtual_twist not in (0, 1, 2):
            raise ValueError(
                f"dfr_virtual_twist must be 0, 1, or 2, got {self.dfr_virtual_twist!r}"
            )

        if not isinstance(self.u_cp_solved, bool):
            raise ValueError(
                f"u_cp_solved must be a bool, got {self.u_cp_solved!r}"
            )

        if self.corner_co_multiset is not None:
            if not isinstance(self.corner_co_multiset, tuple) or len(self.corner_co_multiset) != 4:
                raise ValueError("corner_co_multiset must be a tuple of 4 ints or None")
            for val in self.corner_co_multiset:
                if not _is_strict_int(val) or val not in (0, 1, 2):
                    raise ValueError(
                        f"corner_co_multiset elements must be 0, 1, or 2, got {val!r}"
                    )
            if self.corner_co_multiset != tuple(sorted(self.corner_co_multiset)):
                raise ValueError("corner_co_multiset must be sorted in ascending order")
            for u_corner in ("UFR", "UFL", "UBL", "UBR"):
                if self.pieces[u_corner].orient_offset is None:
                    raise ValueError(
                        "corner_co_multiset cannot be combined with orient_offset=None "
                        f"on U-layer corner {u_corner!r}"
                    )
            dfr_spec = self.pieces["DFR"]
            if (
                dfr_spec.perm != "ignore"
                and self.dfr_virtual_twist == 0
                and dfr_spec.orient_offset is not None
            ):
                if (sum(self.corner_co_multiset) + dfr_spec.orient_offset) % 3 != 0:
                    raise ValueError(
                        "corner_co_multiset sum + DFR orient_offset must be 0 mod 3"
                    )

    def non_zero_orient_offsets(self) -> int:
        """Return count of pieces with a non-zero orientation offset."""
        count = sum(
            1
            for spec in self.pieces.values()
            if spec.orient_offset is not None and spec.orient_offset != 0
        )
        if self.dfr_virtual_twist != 0:
            count += 1
        if self.corner_co_multiset is not None and all(
            self.pieces[c].orient_offset == 0 for c in ("UFR", "UFL", "UBL", "UBR")
        ):
            count += sum(1 for x in self.corner_co_multiset if x != 0)
        return count

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a JSON-safe dictionary."""
        payload: dict[str, Any] = {
            "name": self.name,
            "pieces": {k: v.to_dict() for k, v in self.pieces.items()},
            "piece_separation": [list(group) for group in self.piece_separation],
            "step1_gens": list(self.step1_gens),
            "step2_gens": list(self.step2_gens),
            "allowed_pre_adjust": list(self.allowed_pre_adjust),
            "allowed_post_adjust": list(self.allowed_post_adjust),
        }
        if self.corner_co_multiset is not None:
            payload["corner_co_multiset"] = list(self.corner_co_multiset)
        if self.dfr_virtual_twist != 0:
            payload["dfr_virtual_twist"] = self.dfr_virtual_twist
        if self.u_cp_solved:
            payload["u_cp_solved"] = True
        return payload

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> IntermediateStateSpec:
        """Deserialize an IntermediateStateSpec from a dictionary."""
        if not isinstance(data, dict):
            raise ValueError("IntermediateStateSpec data must be a dict")

        raw_pieces = data["pieces"]
        if not isinstance(raw_pieces, dict):
            raise ValueError("pieces must be a dict")
        pieces = {
            key: (val if isinstance(val, PieceSpec) else PieceSpec.from_dict(val))
            for key, val in raw_pieces.items()
        }

        raw_sep = data.get("piece_separation", ())
        if isinstance(raw_sep, (str, bytes)) or not isinstance(raw_sep, (list, tuple)):
            raise ValueError("piece_separation must be a list or tuple of groups")
        piece_separation = tuple(
            _as_tuple_of_str(group, "piece_separation group") for group in raw_sep
        )

        raw_multiset = data.get("corner_co_multiset")
        if raw_multiset is None:
            corner_co_multiset = None
        elif isinstance(raw_multiset, (list, tuple)) and not isinstance(raw_multiset, (str, bytes)):
            if not all(_is_strict_int(v) for v in raw_multiset):
                raise ValueError("corner_co_multiset elements must be strict ints")
            corner_co_multiset = tuple(raw_multiset)
        else:
            raise ValueError("corner_co_multiset must be a list/tuple of 4 ints or None")

        dfr_virtual_twist = data.get("dfr_virtual_twist", 0)
        u_cp_solved = data.get("u_cp_solved", False)

        return cls(
            name=data["name"],
            pieces=pieces,
            piece_separation=piece_separation,
            step1_gens=_as_tuple_of_str(data.get("step1_gens", _DEFAULT_GENS), "step1_gens"),
            step2_gens=_as_tuple_of_str(data.get("step2_gens", _DEFAULT_GENS), "step2_gens"),
            allowed_pre_adjust=_as_tuple_of_str(
                data.get("allowed_pre_adjust", _DEFAULT_ADJUST), "allowed_pre_adjust"
            ),
            allowed_post_adjust=_as_tuple_of_str(
                data.get("allowed_post_adjust", _DEFAULT_ADJUST), "allowed_post_adjust"
            ),
            corner_co_multiset=corner_co_multiset,
            dfr_virtual_twist=dfr_virtual_twist,
            u_cp_solved=u_cp_solved,
        )


@dataclass(frozen=True)
class MethodSpec:
    """Full specification of a two-step (or single-step) last-slot/last-layer method."""

    name: str
    intermediate: IntermediateStateSpec | None
    step1_alg_count: int
    step2_alg_count: int
    looks: int = 2
    skip_rate: float = 0.0
    notes: str = ""

    def __post_init__(self) -> None:
        _validate_non_empty_str(self.name, "name")

        if self.intermediate is not None and not isinstance(
            self.intermediate, IntermediateStateSpec
        ):
            raise ValueError("intermediate must be an IntermediateStateSpec or None")

        if not _is_strict_int(self.step1_alg_count) or self.step1_alg_count < 0:
            raise ValueError("step1_alg_count must be a non-negative int")

        if not _is_strict_int(self.step2_alg_count) or self.step2_alg_count < 0:
            raise ValueError("step2_alg_count must be a non-negative int")

        if not _is_strict_int(self.looks) or self.looks < 1:
            raise ValueError("looks must be an int >= 1")

        if not _is_strict_number(self.skip_rate) or not (0.0 <= self.skip_rate <= 1.0):
            raise ValueError("skip_rate must be a number between 0.0 and 1.0 inclusive")

        if not isinstance(self.notes, str):
            raise ValueError("notes must be a string")

    @property
    def total_algs(self) -> int:
        """Return total algorithm count across both steps."""
        return self.step1_alg_count + self.step2_alg_count

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a JSON-safe dictionary."""
        return {
            "name": self.name,
            "intermediate": (
                self.intermediate.to_dict() if self.intermediate is not None else None
            ),
            "step1_alg_count": self.step1_alg_count,
            "step2_alg_count": self.step2_alg_count,
            "looks": self.looks,
            "skip_rate": self.skip_rate,
            "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> MethodSpec:
        """Deserialize a MethodSpec from a dictionary."""
        if not isinstance(data, dict):
            raise ValueError("MethodSpec data must be a dict")

        raw_intermediate = data.get("intermediate")
        if raw_intermediate is None:
            intermediate = None
        elif isinstance(raw_intermediate, IntermediateStateSpec):
            intermediate = raw_intermediate
        elif isinstance(raw_intermediate, dict):
            intermediate = IntermediateStateSpec.from_dict(raw_intermediate)
        else:
            raise ValueError("intermediate must be a dict, IntermediateStateSpec, or None")

        return cls(
            name=data["name"],
            intermediate=intermediate,
            step1_alg_count=data["step1_alg_count"],
            step2_alg_count=data["step2_alg_count"],
            looks=data.get("looks", 2),
            skip_rate=data.get("skip_rate", 0.0),
            notes=data.get("notes", ""),
        )
