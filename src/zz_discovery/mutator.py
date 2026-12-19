"""Evolutionary and LLM-guided bottleneck mutators for IntermediateStateSpec."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import random
import re
from typing import Any
import urllib.error
import urllib.request

from .evaluator import EvaluationReport
from .spec import (
    ACTIVE_CORNERS,
    ACTIVE_EDGES,
    IntermediateStateSpec,
    PieceSpec,
)

ERGONOMIC_GEN_SETS: tuple[tuple[str, ...], ...] = (
    ("R", "U", "D"),
    ("R", "U", "F"),
    ("R", "U", "L"),
    ("R", "U", "D", "F"),
    ("R", "U", "D", "L"),
    ("R", "U", "F", "L"),
)

ADJUST_PRESETS: tuple[tuple[str, ...], ...] = (
    ("", "U", "U'", "U2"),
    ("",),
    ("", "U", "U'", "U2", "D", "D'", "D2"),
)

_SEPARATION_PRESETS: tuple[tuple[tuple[str, ...], ...], ...] = (
    (("UF", "UB"), ("UL", "UR")),
    (("UFR", "UBL"), ("UFL", "UBR")),
    (("UFR", "UFL"), ("UBL", "UBR")),
    (("UFR", "UFL", "UBL", "UBR"), ("DFR",)),
    (("UF", "UL", "UB", "UR"), ("FR",)),
)

_PSEUDO_SLOT_PRESETS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("FR", ("FR", "UR")),
    ("FR", ("FR", "UF")),
    ("DFR", ("DFR", "UFR")),
    ("DFR", ("DFR", "UBR")),
)

_COUPLED_PHASING_PRESETS: tuple[tuple[tuple[str, ...], ...], ...] = (
    (("UF", "UB"),),
    (("UL", "UR"),),
    (("UFR", "UBL"),),
    (("UFL", "UBR"),),
    (("UF", "UB"), ("UL", "UR")),
    (("UFR", "UBL"), ("UFL", "UBR")),
)

_COUPLED_PHASING_WEIGHTS: tuple[float, ...] = (3.0, 3.0, 3.0, 3.0, 1.0, 1.0)

_PERM_MODES: tuple[str, ...] = ("solved", "any", "subset", "ignore")
_LL_CORNERS: tuple[str, ...] = ("UFR", "UFL", "UBL", "UBR")
_LL_EDGES: tuple[str, ...] = ("UF", "UL", "UB", "UR")

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)


@dataclass(frozen=True)
class MutationResult:
    """Output of a single spec mutation operator."""

    spec: IntermediateStateSpec
    op_name: str
    description: str


def _structural_hash(
    pieces: dict[str, PieceSpec],
    piece_separation: tuple[tuple[str, ...], ...],
    step1_gens: tuple[str, ...],
    step2_gens: tuple[str, ...],
    allowed_pre_adjust: tuple[str, ...],
    allowed_post_adjust: tuple[str, ...],
    corner_co_multiset: tuple[int, ...] | None = None,
    dfr_virtual_twist: int = 0,
) -> str:
    payload: dict[str, Any] = {
        "pieces": {k: v.to_dict() for k, v in pieces.items()},
        "piece_separation": [list(g) for g in piece_separation],
        "step1_gens": list(step1_gens),
        "step2_gens": list(step2_gens),
        "allowed_pre_adjust": list(allowed_pre_adjust),
        "allowed_post_adjust": list(allowed_post_adjust),
    }
    if corner_co_multiset is not None:
        payload["corner_co_multiset"] = list(corner_co_multiset)
    if dfr_virtual_twist != 0:
        payload["dfr_virtual_twist"] = dfr_virtual_twist
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:8]


def _finalize_spec(
    generation: int,
    op_name: str,
    pieces: dict[str, PieceSpec],
    piece_separation: tuple[tuple[str, ...], ...],
    step1_gens: tuple[str, ...],
    step2_gens: tuple[str, ...],
    allowed_pre_adjust: tuple[str, ...],
    allowed_post_adjust: tuple[str, ...],
    corner_co_multiset: tuple[int, ...] | None = None,
    dfr_virtual_twist: int = 0,
) -> IntermediateStateSpec:
    short_hash = _structural_hash(
        pieces,
        piece_separation,
        step1_gens,
        step2_gens,
        allowed_pre_adjust,
        allowed_post_adjust,
        corner_co_multiset=corner_co_multiset,
        dfr_virtual_twist=dfr_virtual_twist,
    )
    name = f"cand_g{generation}_{op_name}_{short_hash}"
    spec = IntermediateStateSpec(
        name=name,
        pieces=pieces,
        piece_separation=piece_separation,
        step1_gens=step1_gens,
        step2_gens=step2_gens,
        allowed_pre_adjust=allowed_pre_adjust,
        allowed_post_adjust=allowed_post_adjust,
        corner_co_multiset=corner_co_multiset,
        dfr_virtual_twist=dfr_virtual_twist,
    )
    return IntermediateStateSpec.from_dict(spec.to_dict())


class EvolutionaryMutator:
    """Stochastic mutator with 8 valid cubing operators over IntermediateStateSpec."""

    OPERATORS: tuple[str, ...] = (
        "twist_corner_offset",
        "flip_edge_offset",
        "toggle_piece_perm",
        "mutate_gens",
        "mutate_piece_separation",
        "mutate_adjust",
        "swap_slot_piece",
        "coupled_phase_relax",
    )
    OPERATOR_WEIGHTS: tuple[float, ...] = (1.0, 0.5, 0.8, 1.2, 0.8, 0.7, 1.5, 1.5)

    def __init__(self, rng: random.Random | None = None) -> None:
        self.rng = rng if rng is not None else random.Random()

    def mutate(
        self,
        parent: IntermediateStateSpec,
        generation: int = 0,
        *,
        op_name: str | None = None,
    ) -> MutationResult:
        """Apply one mutation operator to `parent` and return a validated spec."""
        chosen = (
            op_name
            if op_name is not None
            else self.rng.choices(self.OPERATORS, weights=self.OPERATOR_WEIGHTS, k=1)[0]
        )
        if chosen not in self.OPERATORS:
            raise ValueError(f"Unknown mutation operator: {chosen!r}")

        pieces = dict(parent.pieces)
        piece_separation = parent.piece_separation
        step1_gens = parent.step1_gens
        step2_gens = parent.step2_gens
        allowed_pre_adjust = parent.allowed_pre_adjust
        allowed_post_adjust = parent.allowed_post_adjust
        corner_co_multiset = parent.corner_co_multiset
        dfr_virtual_twist = parent.dfr_virtual_twist

        if chosen == "twist_corner_offset":
            mode_roll = self.rng.random()
            if mode_roll < 0.35:
                # Virtual DFR twist conjugate (Trangium-style Twisted ZZ-CT).
                choices = [t for t in (0, 1, 2) if t != dfr_virtual_twist]
                dfr_virtual_twist = self.rng.choice(choices)
                corner_co_multiset = None
                for corner in ACTIVE_CORNERS:
                    old_c = pieces[corner]
                    pieces[corner] = PieceSpec(
                        piece=corner,
                        perm=old_c.perm,
                        orient_offset=0,
                        subset=old_c.subset,
                    )
                desc = f"set dfr_virtual_twist -> {dfr_virtual_twist}"
            elif mode_roll < 0.70:
                # Coherent DFR orient_offset + AUF-invariant U-layer CO multiset.
                dfr_offset = self.rng.choice((1, 2))
                if dfr_offset == 2:
                    ms_choices = ((0, 0, 0, 1), (1, 1, 1, 1), (0, 0, 2, 2))
                else:
                    ms_choices = ((0, 0, 0, 2), (2, 2, 2, 2), (0, 0, 1, 1))
                corner_co_multiset = self.rng.choice(ms_choices)
                dfr_virtual_twist = 0
                old_dfr = pieces["DFR"]
                pieces["DFR"] = PieceSpec(
                    piece="DFR",
                    perm=old_dfr.perm,
                    orient_offset=dfr_offset,
                    subset=old_dfr.subset,
                )
                for corner in _LL_CORNERS:
                    old_c = pieces[corner]
                    pieces[corner] = PieceSpec(
                        piece=corner,
                        perm=old_c.perm,
                        orient_offset=0,
                        subset=old_c.subset,
                    )
                desc = (
                    f"set DFR orient_offset={dfr_offset}, "
                    f"corner_co_multiset={corner_co_multiset}"
                )
            else:
                corner_co_multiset = None
                dfr_virtual_twist = 0
                target = self.rng.choices(
                    ACTIVE_CORNERS,
                    weights=[1, 1, 1, 1, 4],
                    k=1,
                )[0]
                delta = self.rng.choice((1, 2))
                old_target = pieces[target]
                pieces[target] = PieceSpec(
                    piece=target,
                    perm=old_target.perm,
                    orient_offset=(old_target.orient_offset + delta) % 3,
                    subset=old_target.subset,
                )
                comp = (-delta) % 3
                if target == "DFR" and self.rng.random() < 0.7:
                    for corner in _LL_CORNERS:
                        old_c = pieces[corner]
                        pieces[corner] = PieceSpec(
                            piece=corner,
                            perm=old_c.perm,
                            orient_offset=(old_c.orient_offset + comp) % 3,
                            subset=old_c.subset,
                        )
                    desc = f"twist DFR +{delta} mod 3, LL corners +{comp} mod 3"
                else:
                    partners = [c for c in ACTIVE_CORNERS if c != target]
                    partner = self.rng.choice(partners)
                    old_p = pieces[partner]
                    pieces[partner] = PieceSpec(
                        piece=partner,
                        perm=old_p.perm,
                        orient_offset=(old_p.orient_offset + comp) % 3,
                        subset=old_p.subset,
                    )
                    desc = f"twist {target} +{delta} mod 3, balance {partner} +{comp} mod 3"

        elif chosen == "flip_edge_offset":
            target = self.rng.choices(
                ACTIVE_EDGES,
                weights=[1, 1, 1, 1, 3],
                k=1,
            )[0]
            old_target = pieces[target]
            new_orient = (old_target.orient_offset + 1) % 2
            pieces[target] = PieceSpec(
                piece=target,
                perm=old_target.perm,
                orient_offset=new_orient,
                subset=old_target.subset,
            )
            any_flipped = any(
                pieces[e].orient_offset == 1 for e in ACTIVE_EDGES
            )
            if any_flipped:
                if "F" not in step1_gens and "B" not in step1_gens:
                    step1_gens = step1_gens + ("F",)
                if "F" not in step2_gens and "B" not in step2_gens:
                    step2_gens = step2_gens + ("F",)
            desc = f"flip {target} orient_offset -> {new_orient}"

        elif chosen == "toggle_piece_perm":
            all_pieces = ACTIVE_CORNERS + ACTIVE_EDGES
            target = self.rng.choice(all_pieces)
            old_target = pieces[target]
            options = [m for m in _PERM_MODES if m != old_target.perm]
            new_perm = self.rng.choice(options)
            if new_perm == "subset":
                pool = ACTIVE_CORNERS if target in ACTIVE_CORNERS else ACTIVE_EDGES
                others = [p for p in pool if p != target]
                extra_count = self.rng.choice((1, 2))
                chosen_others = self.rng.sample(others, k=extra_count)
                new_subset = tuple(sorted([target, *chosen_others]))
            else:
                new_subset = ()
            new_orient_offset = old_target.orient_offset
            if (
                target == "DFR"
                and new_perm != "ignore"
                and corner_co_multiset is not None
                and dfr_virtual_twist == 0
                and (sum(corner_co_multiset) + new_orient_offset) % 3 != 0
            ):
                new_orient_offset = (-sum(corner_co_multiset)) % 3
            pieces[target] = PieceSpec(
                piece=target,
                perm=new_perm,
                orient_offset=new_orient_offset,
                subset=new_subset,
            )
            desc = f"toggle {target} perm {old_target.perm} -> {new_perm}"

        elif chosen == "mutate_gens":
            field_name = self.rng.choice(("step1_gens", "step2_gens"))
            current = step1_gens if field_name == "step1_gens" else step2_gens
            any_flipped = any(pieces[e].orient_offset == 1 for e in ACTIVE_EDGES)
            if any_flipped:
                pool = [g for g in ERGONOMIC_GEN_SETS if "F" in g or "B" in g]
                candidates = [g for g in pool if g != current]
                if not candidates:
                    candidates = [g for g in ERGONOMIC_GEN_SETS if g != current]
            else:
                candidates = [g for g in ERGONOMIC_GEN_SETS if g != current]
            new_gens = self.rng.choice(candidates)
            if field_name == "step1_gens":
                step1_gens = new_gens
            else:
                step2_gens = new_gens
            desc = f"set {field_name} -> {new_gens}"

        elif chosen == "mutate_piece_separation":
            if piece_separation and self.rng.random() < 0.35:
                piece_separation = ()
                desc = "clear piece_separation"
            elif piece_separation and self.rng.random() < 0.5:
                alt = [p for p in _SEPARATION_PRESETS if p != piece_separation]
                piece_separation = self.rng.choice(alt)
                desc = f"tweak piece_separation -> {piece_separation}"
            else:
                candidates = [p for p in _SEPARATION_PRESETS if p != piece_separation]
                piece_separation = self.rng.choice(candidates)
                desc = f"set piece_separation -> {piece_separation}"

        elif chosen == "swap_slot_piece":
            parent_hash = _structural_hash(
                pieces,
                piece_separation,
                step1_gens,
                step2_gens,
                allowed_pre_adjust,
                allowed_post_adjust,
                corner_co_multiset=corner_co_multiset,
                dfr_virtual_twist=dfr_virtual_twist,
            )

            def _strip_slot_groups(
                sep: tuple[tuple[str, ...], ...],
            ) -> tuple[tuple[str, ...], ...]:
                return tuple(g for g in sep if "FR" not in g and "DFR" not in g)

            def _normalize_corner_co() -> None:
                nonlocal corner_co_multiset, dfr_virtual_twist
                corner_co_multiset = None
                dfr_virtual_twist = 0
                for corner in ACTIVE_CORNERS:
                    old_c = pieces[corner]
                    pieces[corner] = PieceSpec(
                        piece=corner,
                        perm=old_c.perm,
                        orient_offset=0,
                        subset=old_c.subset,
                    )

            piece_separation = _strip_slot_groups(piece_separation)
            dfr_old = pieces["DFR"]
            fr_old = pieces["FR"]

            if self.rng.random() < 0.65:
                # Direct FR <-> DFR slot-dual swap.
                if fr_old.perm == "solved" and dfr_old.perm != "solved":
                    target_slot, relaxed_slot = "DFR", "FR"
                elif dfr_old.perm == "solved" and fr_old.perm != "solved":
                    target_slot, relaxed_slot = "FR", "DFR"
                elif fr_old.perm == "solved" and dfr_old.perm == "solved":
                    relaxed_slot = self.rng.choice(("FR", "DFR"))
                    target_slot = "DFR" if relaxed_slot == "FR" else "FR"
                else:
                    target_slot = self.rng.choice(("FR", "DFR"))
                    relaxed_slot = "DFR" if target_slot == "FR" else "FR"

                if (
                    dfr_virtual_twist != 0
                    or corner_co_multiset is not None
                    or sum(pieces[c].orient_offset for c in ACTIVE_CORNERS) % 3 != 0
                    or pieces["DFR"].orient_offset != 0
                ):
                    _normalize_corner_co()

                pieces[relaxed_slot] = PieceSpec(
                    piece=relaxed_slot,
                    perm="any",
                    orient_offset=0,
                    subset=(),
                )
                pieces[target_slot] = PieceSpec(
                    piece=target_slot,
                    perm="solved",
                    orient_offset=0,
                    subset=(),
                )
                desc = f"swap slot dual: {target_slot}=solved, {relaxed_slot}=any"
            else:
                # Pseudo-slot perm="subset" variant.
                filtered_presets = [
                    (slot_piece, slot_subset)
                    for slot_piece, slot_subset in _PSEUDO_SLOT_PRESETS
                    if not (
                        pieces[slot_piece].perm == "subset"
                        and pieces[slot_piece].subset == slot_subset
                        and pieces["DFR" if slot_piece == "FR" else "FR"].perm == "any"
                    )
                ]
                slot_piece, slot_subset = self.rng.choice(
                    filtered_presets if filtered_presets else list(_PSEUDO_SLOT_PRESETS)
                )
                other_slot = "DFR" if slot_piece == "FR" else "FR"
                if (
                    dfr_virtual_twist != 0
                    or corner_co_multiset is not None
                    or sum(pieces[c].orient_offset for c in ACTIVE_CORNERS) % 3 != 0
                    or (slot_piece == "DFR" and pieces["DFR"].orient_offset != 0)
                ):
                    _normalize_corner_co()
                pieces[slot_piece] = PieceSpec(
                    piece=slot_piece,
                    perm="subset",
                    orient_offset=0,
                    subset=slot_subset,
                )
                pieces[other_slot] = PieceSpec(
                    piece=other_slot,
                    perm="any",
                    orient_offset=0,
                    subset=(),
                )
                desc = f"pseudo-slot {slot_piece} in {slot_subset}, {other_slot}=any"

            if (
                _structural_hash(
                    pieces,
                    piece_separation,
                    step1_gens,
                    step2_gens,
                    allowed_pre_adjust,
                    allowed_post_adjust,
                    corner_co_multiset=corner_co_multiset,
                    dfr_virtual_twist=dfr_virtual_twist,
                )
                == parent_hash
            ):
                _normalize_corner_co()
                alt_target = "FR" if pieces["DFR"].perm == "solved" else "DFR"
                alt_other = "DFR" if alt_target == "FR" else "FR"
                pieces[alt_target] = PieceSpec(
                    piece=alt_target,
                    perm="solved",
                    orient_offset=0,
                    subset=(),
                )
                pieces[alt_other] = PieceSpec(
                    piece=alt_other,
                    perm="any",
                    orient_offset=0,
                    subset=(),
                )
                desc = f"swap slot dual: {alt_target}=solved, {alt_other}=any"

        elif chosen == "coupled_phase_relax":
            parent_hash = _structural_hash(
                pieces,
                piece_separation,
                step1_gens,
                step2_gens,
                allowed_pre_adjust,
                allowed_post_adjust,
                corner_co_multiset=corner_co_multiset,
                dfr_virtual_twist=dfr_virtual_twist,
            )
            # Normalize orientations so CO parity is 0 mod 3 and solved cube stays in S_mid.
            corner_co_multiset = None
            dfr_virtual_twist = 0
            for piece_name in ACTIVE_CORNERS + ACTIVE_EDGES:
                old_p = pieces[piece_name]
                pieces[piece_name] = PieceSpec(
                    piece=piece_name,
                    perm=old_p.perm,
                    orient_offset=0,
                    subset=old_p.subset,
                )

            constrained_slots = [
                p for p in ("FR", "DFR") if pieces[p].perm in ("solved", "subset")
            ]
            constrained_ll = [
                p for p in (_LL_CORNERS + _LL_EDGES) if pieces[p].perm in ("solved", "subset")
            ]
            has_sep = bool(piece_separation)

            def _relax_pieces(targets: tuple[str, ...] | list[str]) -> None:
                for p in targets:
                    pieces[p] = PieceSpec(
                        piece=p,
                        perm="any",
                        orient_offset=0,
                        subset=(),
                    )

            def _pick_phasing(
                exclude: tuple[tuple[str, ...], ...] | None = None,
            ) -> tuple[tuple[str, ...], ...]:
                pairs = [
                    (preset, weight)
                    for preset, weight in zip(
                        _COUPLED_PHASING_PRESETS,
                        _COUPLED_PHASING_WEIGHTS,
                    )
                    if preset != exclude
                ]
                if not pairs:
                    pairs = list(zip(_COUPLED_PHASING_PRESETS, _COUPLED_PHASING_WEIGHTS))
                presets = [p for p, _ in pairs]
                weights = [w for _, w in pairs]
                return self.rng.choices(presets, weights=weights, k=1)[0]

            if has_sep and self.rng.random() < 0.55:
                # Reverse coupled step: clear phasing, relax LL, tighten one slot piece.
                piece_separation = ()
                _relax_pieces(_LL_CORNERS + _LL_EDGES)
                if pieces["FR"].perm == "solved" and pieces["DFR"].perm != "solved":
                    tighten_slot, relax_slot = "DFR", "FR"
                elif pieces["DFR"].perm == "solved" and pieces["FR"].perm != "solved":
                    tighten_slot, relax_slot = "FR", "DFR"
                else:
                    tighten_slot = self.rng.choice(("DFR", "FR"))
                    relax_slot = "FR" if tighten_slot == "DFR" else "DFR"
                pieces[tighten_slot] = PieceSpec(
                    piece=tighten_slot,
                    perm="solved",
                    orient_offset=0,
                    subset=(),
                )
                pieces[relax_slot] = PieceSpec(
                    piece=relax_slot,
                    perm="any",
                    orient_offset=0,
                    subset=(),
                )
                desc = f"coupled relax sep, tighten {tighten_slot}=solved"
            elif len(constrained_slots) == 2:
                # Both slots constrained (e.g., seed_wv_pll): relax LL and at least one slot.
                _relax_pieces(constrained_ll)
                if self.rng.random() < 0.5:
                    keep_slot = self.rng.choice(("FR", "DFR"))
                    drop_slot = "DFR" if keep_slot == "FR" else "FR"
                    pieces[keep_slot] = PieceSpec(
                        piece=keep_slot,
                        perm="solved",
                        orient_offset=0,
                        subset=(),
                    )
                    pieces[drop_slot] = PieceSpec(
                        piece=drop_slot,
                        perm="any",
                        orient_offset=0,
                        subset=(),
                    )
                    piece_separation = ()
                    desc = f"coupled relax {drop_slot} & LL, keep {keep_slot}=solved"
                else:
                    _relax_pieces(("FR", "DFR"))
                    piece_separation = _pick_phasing(exclude=parent.piece_separation)
                    desc = f"coupled relax slots & LL, phase {piece_separation}"
            else:
                # Default: relax constrained slots & LL, tighten coupled phasing preset.
                _relax_pieces(constrained_slots)
                _relax_pieces(constrained_ll)
                piece_separation = _pick_phasing(exclude=parent.piece_separation)
                desc = f"coupled relax slots/LL, phase {piece_separation}"

            if (
                _structural_hash(
                    pieces,
                    piece_separation,
                    step1_gens,
                    step2_gens,
                    allowed_pre_adjust,
                    allowed_post_adjust,
                    corner_co_multiset=corner_co_multiset,
                    dfr_virtual_twist=dfr_virtual_twist,
                )
                == parent_hash
            ):
                _relax_pieces(("FR", "DFR") + _LL_CORNERS + _LL_EDGES)
                piece_separation = _pick_phasing(exclude=piece_separation)
                desc = f"coupled relax slots/LL, phase {piece_separation}"

        else:  # mutate_adjust
            field_name = self.rng.choice(("allowed_pre_adjust", "allowed_post_adjust"))
            current = (
                allowed_pre_adjust
                if field_name == "allowed_pre_adjust"
                else allowed_post_adjust
            )
            candidates = [preset for preset in ADJUST_PRESETS if preset != current]
            new_preset = self.rng.choice(candidates)
            if field_name == "allowed_pre_adjust":
                allowed_pre_adjust = new_preset
            else:
                allowed_post_adjust = new_preset
            desc = f"set {field_name} -> {new_preset}"

        spec = _finalize_spec(
            generation,
            chosen,
            pieces,
            piece_separation,
            step1_gens,
            step2_gens,
            allowed_pre_adjust,
            allowed_post_adjust,
            corner_co_multiset=corner_co_multiset,
            dfr_virtual_twist=dfr_virtual_twist,
        )
        return MutationResult(spec=spec, op_name=chosen, description=desc)


def _chat_completions_url(endpoint_url: str) -> str:
    base = endpoint_url.rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    if base.endswith("/v1"):
        return f"{base}/chat/completions"
    return f"{base}/v1/chat/completions"


def _extract_json_object(text: str) -> dict[str, Any]:
    stripped = text.strip()
    fence = _JSON_FENCE_RE.search(stripped)
    if fence is not None:
        stripped = fence.group(1).strip()
    try:
        parsed = json.loads(stripped)
    except json.JSONDecodeError:
        start = stripped.find("{")
        end = stripped.rfind("}")
        if start == -1 or end <= start:
            raise
        parsed = json.loads(stripped[start : end + 1])
    if not isinstance(parsed, dict):
        raise ValueError("LLM response JSON must be an object")
    return parsed


class LLMBottleneckMutator:
    """OpenAI-compatible bottleneck-driven mutator with graceful evolutionary fallback."""

    def __init__(
        self,
        endpoint_url: str,
        model: str,
        api_key: str = "strata-local",
        timeout_s: float = 30.0,
        fallback: EvolutionaryMutator | None = None,
    ) -> None:
        self.endpoint_url = endpoint_url
        self.model = model
        self.api_key = api_key
        self.timeout_s = timeout_s
        self.fallback = fallback if fallback is not None else EvolutionaryMutator()

    def build_prompt_payload(
        self,
        parent: IntermediateStateSpec,
        report: EvaluationReport | None = None,
        *,
        max_algs: int = 220,
        stepping_stone_max_algs: int | None = None,
    ) -> dict[str, Any]:
        """Build the structured JSON prompt payload for bottleneck-guided LLM mutation."""
        bottlenecks = list(report.bottlenecks[:5]) if report is not None else []
        rec_breakdowns = (
            [
                {
                    "v_blind": float(rb.v_blind),
                    "k_min": int(rb.k_min),
                    "t_offset": float(rb.t_offset),
                    "total_score": float(rb.total_score),
                    "collision_groups": int(rb.collision_groups),
                }
                for rb in report.rec_breakdowns
            ]
            if report is not None
            else []
        )
        budget_note = f"<= {max_algs}"
        if stepping_stone_max_algs is not None and stepping_stone_max_algs > max_algs:
            budget_note += (
                f" (stepping-stone intermediates up to <= {stepping_stone_max_algs} are allowed)"
            )
        return {
            "task": (
                "Propose a single improved IntermediateStateSpec JSON object to reduce "
                f"worst-case MCC bottlenecks and recognition cost while targeting total alg count {budget_note}. "
                "Prefer coupled phasing + relaxation mutations (e.g., pair a piece_separation like "
                "[[\"UF\", \"UB\"]] or [[\"UF\", \"UB\"], [\"UL\", \"UR\"]] with relaxing a constrained slot piece, "
                "keeping corner CO sum 0 mod 3 and the solved cube inside S_mid), slot-dual swaps "
                "(DFR=solved/FR=any or pseudo-slot subset), and balanced Step 2 generator sets "
                "such as [\"R\", \"U\", \"D\", \"L\"], [\"R\", \"U\", \"F\", \"L\"], or [\"R\", \"U\", \"D\", \"F\"]. "
                "Return ONLY valid JSON matching the parent schema."
            ),
            "parent_spec": parent.to_dict(),
            "target_budget": max_algs,
            **(
                {"stepping_stone_max_algs": stepping_stone_max_algs}
                if stepping_stone_max_algs is not None
                else {}
            ),
            "parent_n_algs": report.n_algs if report is not None else None,
            "parent_total_cost": report.total_cost if report is not None else None,
            "rec_breakdowns": rec_breakdowns,
            "top_bottlenecks": [
                {"alg": alg, "mcc": cost} for alg, cost in bottlenecks
            ],
        }

    def mutate(
        self,
        parent: IntermediateStateSpec,
        report: EvaluationReport | None = None,
        generation: int = 0,
        *,
        parent_report: EvaluationReport | None = None,
        max_algs: int = 220,
        stepping_stone_max_algs: int | None = None,
    ) -> MutationResult:
        """Request a mutated IntermediateStateSpec from an LLM endpoint, or fall back."""
        effective_report = report if report is not None else parent_report
        prompt = self.build_prompt_payload(
            parent,
            report=effective_report,
            max_algs=max_algs,
            stepping_stone_max_algs=stepping_stone_max_algs,
        )
        body = {
            "model": self.model,
            "temperature": 0.4,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You are a Rubik's Cube method discovery assistant. "
                        "Respond strictly with a single JSON object representing an IntermediateStateSpec."
                    ),
                },
                {"role": "user", "content": json.dumps(prompt)},
            ],
        }

        url = _chat_completions_url(self.endpoint_url)
        req = urllib.request.Request(
            url=url,
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                raw_bytes = resp.read()
            payload = json.loads(raw_bytes.decode("utf-8"))
            content = payload["choices"][0]["message"]["content"]
            if not isinstance(content, str):
                raise ValueError("LLM message content must be a string")
            spec_dict = _extract_json_object(content)
            candidate = IntermediateStateSpec.from_dict(spec_dict)
            finalized = _finalize_spec(
                generation,
                "llm_bottleneck",
                candidate.pieces,
                candidate.piece_separation,
                candidate.step1_gens,
                candidate.step2_gens,
                candidate.allowed_pre_adjust,
                candidate.allowed_post_adjust,
                corner_co_multiset=candidate.corner_co_multiset,
                dfr_virtual_twist=candidate.dfr_virtual_twist,
            )
            return MutationResult(
                spec=finalized,
                op_name="llm_bottleneck",
                description=f"LLM ({self.model}) bottleneck mutation from {parent.name}",
            )
        except (
            urllib.error.URLError,
            TimeoutError,
            OSError,
            json.JSONDecodeError,
            KeyError,
            IndexError,
            TypeError,
            ValueError,
        ):
            return self.fallback.mutate(parent, generation=generation)
