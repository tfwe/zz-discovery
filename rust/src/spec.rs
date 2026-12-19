use std::collections::{BTreeMap, BTreeSet};

use serde::{Deserialize, Serialize};

use crate::cube::{Cube5c5e, ACTIVE_CORNERS, ACTIVE_EDGES};

fn default_perm() -> String {
    "any".to_string()
}

fn default_gens() -> Vec<String> {
    vec!["R".to_string(), "U".to_string(), "D".to_string()]
}

fn default_adjust() -> Vec<String> {
    vec![
        "".to_string(),
        "U".to_string(),
        "U'".to_string(),
        "U2".to_string(),
    ]
}

fn is_zero_u8(v: &u8) -> bool {
    *v == 0
}

fn default_orient_offset() -> Option<u8> {
    Some(0)
}

fn is_false(v: &bool) -> bool {
    !*v
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct PieceSpec {
    pub piece: String,
    #[serde(default = "default_perm")]
    pub perm: String,
    #[serde(default = "default_orient_offset")]
    pub orient_offset: Option<u8>,
    #[serde(default)]
    pub subset: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct IntermediateStateSpec {
    pub name: String,
    pub pieces: BTreeMap<String, PieceSpec>,
    #[serde(default)]
    pub piece_separation: Vec<Vec<String>>,
    #[serde(default = "default_gens")]
    pub step1_gens: Vec<String>,
    #[serde(default = "default_gens")]
    pub step2_gens: Vec<String>,
    #[serde(default = "default_adjust")]
    pub allowed_pre_adjust: Vec<String>,
    #[serde(default = "default_adjust")]
    pub allowed_post_adjust: Vec<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub corner_co_multiset: Option<[u8; 4]>,
    #[serde(default, skip_serializing_if = "is_zero_u8")]
    pub dfr_virtual_twist: u8,
    #[serde(default, skip_serializing_if = "is_false")]
    pub u_cp_solved: bool,
}

pub fn corner_index(name: &str) -> Option<usize> {
    ACTIVE_CORNERS.iter().position(|&n| n == name)
}

pub fn edge_index(name: &str) -> Option<usize> {
    ACTIVE_EDGES.iter().position(|&n| n == name)
}

pub fn is_active_piece(name: &str) -> bool {
    corner_index(name).is_some() || edge_index(name).is_some()
}

impl IntermediateStateSpec {
    pub fn validate(&self) -> Result<(), String> {
        if self.name.trim().is_empty() {
            return Err("name must be a non-empty string".to_string());
        }

        let expected: BTreeSet<&str> = ACTIVE_CORNERS
            .iter()
            .chain(ACTIVE_EDGES.iter())
            .copied()
            .collect();
        let actual: BTreeSet<&str> = self.pieces.keys().map(String::as_str).collect();
        if actual != expected {
            return Err(
                "pieces must contain exactly the 10 active pieces with no unknown keys".to_string(),
            );
        }

        for (key, ps) in &self.pieces {
            if ps.piece != *key {
                return Err(format!(
                    "pieces[{:?}].piece ({:?}) must match key",
                    key, ps.piece
                ));
            }
            if !matches!(ps.perm.as_str(), "solved" | "any" | "subset" | "ignore") {
                return Err(format!("Invalid perm mode: {:?}", ps.perm));
            }
            if let Some(_) = corner_index(key) {
                if let Some(o) = ps.orient_offset {
                    if o >= 3 {
                        return Err(format!("Invalid orient_offset {} for corner {}", o, key));
                    }
                }
                for target in &ps.subset {
                    if corner_index(target).is_none() {
                        return Err(format!(
                            "Invalid corner subset piece {:?} for {}",
                            target, key
                        ));
                    }
                }
            } else {
                if let Some(o) = ps.orient_offset {
                    if o >= 2 {
                        return Err(format!("Invalid orient_offset {} for edge {}", o, key));
                    }
                }
                for target in &ps.subset {
                    if edge_index(target).is_none() {
                        return Err(format!(
                            "Invalid edge subset piece {:?} for {}",
                            target, key
                        ));
                    }
                }
            }
            if ps.perm == "subset" && ps.subset.is_empty() {
                return Err(format!(
                    "subset must be non-empty when perm == 'subset' (piece {})",
                    key
                ));
            }
        }

        for group in &self.piece_separation {
            for piece_name in group {
                if !is_active_piece(piece_name) {
                    return Err(format!(
                        "Invalid active piece {:?} in piece_separation",
                        piece_name
                    ));
                }
            }
        }

        for adj in &self.allowed_pre_adjust {
            Cube5c5e::solved()
                .apply_alg(adj)
                .map_err(|e| format!("Invalid allowed_pre_adjust {:?}: {}", adj, e))?;
        }
        for adj in &self.allowed_post_adjust {
            Cube5c5e::solved()
                .apply_alg(adj)
                .map_err(|e| format!("Invalid allowed_post_adjust {:?}: {}", adj, e))?;
        }

        if self.dfr_virtual_twist >= 3 {
            return Err(format!(
                "dfr_virtual_twist must be 0, 1, or 2, got {}",
                self.dfr_virtual_twist
            ));
        }

        if let Some(m) = self.corner_co_multiset {
            for &v in &m {
                if v >= 3 {
                    return Err(format!(
                        "corner_co_multiset elements must be 0, 1, or 2, got {}",
                        v
                    ));
                }
            }
            if !(m[0] <= m[1] && m[1] <= m[2] && m[2] <= m[3]) {
                return Err(format!(
                    "corner_co_multiset must be sorted ascending, got {:?}",
                    m
                ));
            }
            for u_corner in ["UFR", "UFL", "UBL", "UBR"] {
                if self.pieces[u_corner].orient_offset.is_none() {
                    return Err(format!(
                        "corner_co_multiset cannot be combined with orient_offset=None on U-layer corner {}",
                        u_corner
                    ));
                }
            }
            let dfr = &self.pieces["DFR"];
            if dfr.perm != "ignore" && self.dfr_virtual_twist == 0 {
                if let Some(dfr_o) = dfr.orient_offset {
                    let sum: u32 = m.iter().map(|&x| x as u32).sum();
                    if (sum + dfr_o as u32) % 3 != 0 {
                        return Err(format!(
                            "corner_co_multiset sum ({}) + DFR orient_offset ({}) must be 0 mod 3",
                            sum, dfr_o
                        ));
                    }
                }
            }
        }

        Ok(())
    }

    pub fn compile(&self) -> Result<CompiledSpec, String> {
        self.validate()?;

        let mut corner_allowed = [0u16; 5];
        for (p, &name) in ACTIVE_CORNERS.iter().enumerate() {
            let ps = &self.pieces[name];
            let mut slot_mask = 0u8;
            let orient_mask;
            let corner_orient_mask = match ps.orient_offset {
                Some(o) => 1u8 << o,
                None => 0b111,
            };
            match ps.perm.as_str() {
                "solved" => {
                    slot_mask = 1 << p;
                    orient_mask = corner_orient_mask;
                }
                "any" => {
                    slot_mask = 0b1_1111;
                    orient_mask = corner_orient_mask;
                }
                "subset" => {
                    for target in &ps.subset {
                        if let Some(idx) = corner_index(target) {
                            slot_mask |= 1 << idx;
                        }
                    }
                    orient_mask = corner_orient_mask;
                }
                "ignore" => {
                    slot_mask = 0b1_1111;
                    orient_mask = 0b111;
                }
                _ => unreachable!(),
            }

            // Apply piece_separation: for every group containing `p`,
            // piece `p` must reside in one of the corner slots belonging to that group.
            for group in &self.piece_separation {
                if group.iter().any(|g| g == name) {
                    let mut group_slots = 0u8;
                    for g in group {
                        if let Some(idx) = corner_index(g) {
                            group_slots |= 1 << idx;
                        }
                    }
                    slot_mask &= group_slots;
                }
            }

            let effective_orient_mask = if self.corner_co_multiset.is_some() {
                0b111
            } else {
                orient_mask
            };
            let mut mask = 0u16;
            for slot in 0..5 {
                if (slot_mask & (1 << slot)) != 0 {
                    for o in 0..3 {
                        if (effective_orient_mask & (1 << o)) != 0 {
                            mask |= 1 << (slot * 3 + o);
                        }
                    }
                }
            }
            corner_allowed[p] = mask;
        }

        let mut edge_allowed = [0u16; 5];
        for (p, &name) in ACTIVE_EDGES.iter().enumerate() {
            let ps = &self.pieces[name];
            let mut slot_mask = 0u8;
            let orient_mask;
            let edge_orient_mask = match ps.orient_offset {
                Some(o) => 1u8 << o,
                None => 0b11,
            };
            match ps.perm.as_str() {
                "solved" => {
                    slot_mask = 1 << p;
                    orient_mask = edge_orient_mask;
                }
                "any" => {
                    slot_mask = 0b1_1111;
                    orient_mask = edge_orient_mask;
                }
                "subset" => {
                    for target in &ps.subset {
                        if let Some(idx) = edge_index(target) {
                            slot_mask |= 1 << idx;
                        }
                    }
                    orient_mask = edge_orient_mask;
                }
                "ignore" => {
                    slot_mask = 0b1_1111;
                    orient_mask = 0b11;
                }
                _ => unreachable!(),
            }

            for group in &self.piece_separation {
                if group.iter().any(|g| g == name) {
                    let mut group_slots = 0u8;
                    for g in group {
                        if let Some(idx) = edge_index(g) {
                            group_slots |= 1 << idx;
                        }
                    }
                    slot_mask &= group_slots;
                }
            }

            let mut mask = 0u16;
            for slot in 0..5 {
                if (slot_mask & (1 << slot)) != 0 {
                    for o in 0..2 {
                        if (orient_mask & (1 << o)) != 0 {
                            mask |= 1 << (slot * 2 + o);
                        }
                    }
                }
            }
            edge_allowed[p] = mask;
        }

        let dfr_slot_co = if self.corner_co_multiset.is_some() && self.pieces["DFR"].perm != "ignore" {
            self.pieces["DFR"].orient_offset
        } else {
            None
        };

        Ok(CompiledSpec {
            corner_allowed,
            edge_allowed,
            corner_co_multiset: self.corner_co_multiset,
            dfr_slot_co,
            dfr_virtual_twist: self.dfr_virtual_twist,
            u_cp_solved: self.u_cp_solved,
        })
    }
}

/// Precompiled bitmask representation for fast `matches` checks.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct CompiledSpec {
    /// For corner piece `p`, bit `(slot * 3 + orient)` is set iff piece `p` is allowed
    /// in active slot `slot` with orientation `orient`.
    pub corner_allowed: [u16; 5],
    /// For edge piece `p`, bit `(slot * 2 + orient)` is set iff piece `p` is allowed
    /// in active slot `slot` with orientation `orient`.
    pub edge_allowed: [u16; 5],
    /// Optional sorted U-layer corner orientation multiset (AUF-invariant).
    pub corner_co_multiset: Option<[u8; 4]>,
    /// Optional required orientation of slot 4 (DFR) when `corner_co_multiset` is active.
    pub dfr_slot_co: Option<u8>,
    /// Optional virtual DFR-slot twist conjugation (`0`, `1`, or `2`).
    pub dfr_virtual_twist: u8,
    /// When true, U-layer corner permutation must be cyclic (`cp[0..4]` in `C_4`, AUF-invariant).
    pub u_cp_solved: bool,
}

impl CompiledSpec {
    #[inline]
    pub fn is_u_cp_cyclic(cp: &[u8; 8]) -> bool {
        let c0 = cp[0];
        c0 < 4
            && cp[1] == (c0 + 1) % 4
            && cp[2] == (c0 + 2) % 4
            && cp[3] == (c0 + 3) % 4
    }

    #[inline]
    pub fn matches(&self, state: &Cube5c5e) -> bool {
        if !state.is_f2l_minus_1_solved() {
            return false;
        }
        if self.u_cp_solved && !Self::is_u_cp_cyclic(&state.cp) {
            return false;
        }
        let eff_co: [u8; 5] = if self.dfr_virtual_twist == 0 {
            [state.co[0], state.co[1], state.co[2], state.co[3], state.co[4]]
        } else {
            let t = self.dfr_virtual_twist;
            let mut out = [0u8; 5];
            for slot in 0..5 {
                let mut c = state.co[slot];
                if slot == 4 {
                    c = (c + 3 - t) % 3;
                }
                if state.cp[slot] == 4 {
                    c = (c + t) % 3;
                }
                out[slot] = c;
            }
            out
        };
        for slot in 0..5 {
            let cp = state.cp[slot] as usize;
            let co = eff_co[slot] as usize;
            if (self.corner_allowed[cp] & (1u16 << (slot * 3 + co))) == 0 {
                return false;
            }
            let ep = state.ep[slot] as usize;
            let eo = state.eo[slot] as usize;
            if (self.edge_allowed[ep] & (1u16 << (slot * 2 + eo))) == 0 {
                return false;
            }
        }
        if let Some(expected_dfr_co) = self.dfr_slot_co {
            if eff_co[4] != expected_dfr_co {
                return false;
            }
        }
        if let Some(target_ms) = self.corner_co_multiset {
            let mut u_co = [eff_co[0], eff_co[1], eff_co[2], eff_co[3]];
            u_co.sort_unstable();
            if u_co != target_ms {
                return false;
            }
        }
        true
    }

    /// Bitmask of allowed slots for edge piece `p` when `eo == 0`.
    #[inline]
    pub fn edge_eo0_slots(&self, p: usize) -> u8 {
        let mut slots = 0u8;
        for slot in 0..5 {
            if (self.edge_allowed[p] & (1u16 << (slot * 2))) != 0 {
                slots |= 1 << slot;
            }
        }
        slots
    }
}

pub fn matches_spec(state: &Cube5c5e, spec: &IntermediateStateSpec) -> bool {
    match spec.compile() {
        Ok(compiled) => compiled.matches(state),
        Err(_) => false,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn make_base_spec() -> IntermediateStateSpec {
        let mut pieces = BTreeMap::new();
        for &c in &ACTIVE_CORNERS {
            pieces.insert(
                c.to_string(),
                PieceSpec {
                    piece: c.to_string(),
                    perm: "any".to_string(),
                    orient_offset: Some(0),
                    subset: vec![],
                },
            );
        }
        for &e in &ACTIVE_EDGES {
            pieces.insert(
                e.to_string(),
                PieceSpec {
                    piece: e.to_string(),
                    perm: if e == "FR" { "solved" } else { "any" }.to_string(),
                    orient_offset: Some(0),
                    subset: vec![],
                },
            );
        }
        IntermediateStateSpec {
            name: "test".to_string(),
            pieces,
            piece_separation: vec![],
            step1_gens: vec!["R".into(), "U".into(), "D".into()],
            step2_gens: vec!["R".into(), "U".into(), "D".into()],
            allowed_pre_adjust: vec!["".into(), "U".into(), "U'".into(), "U2".into()],
            allowed_post_adjust: vec!["".into(), "U".into(), "U'".into(), "U2".into()],
            corner_co_multiset: None,
            dfr_virtual_twist: 0,
            u_cp_solved: false,
        }
    }

    #[test]
    fn piece_spec_orient_offset_serde_semantics() {
        let omitted: PieceSpec = serde_json::from_str(r#"{"piece":"UFR"}"#).unwrap();
        assert_eq!(omitted.orient_offset, Some(0));

        let null_val: PieceSpec =
            serde_json::from_str(r#"{"piece":"UFR","orient_offset":null}"#).unwrap();
        assert_eq!(null_val.orient_offset, None);

        for v in [0u8, 1, 2] {
            let s = format!(r#"{{"piece":"UFR","orient_offset":{}}}"#, v);
            let parsed: PieceSpec = serde_json::from_str(&s).unwrap();
            assert_eq!(parsed.orient_offset, Some(v));
        }
    }

    #[test]
    fn u_cp_solved_serde_omits_false_and_preserves_true() {
        let mut spec = make_base_spec();
        let json_false = serde_json::to_string(&spec).unwrap();
        assert!(!json_false.contains("u_cp_solved"));
        let round_false: IntermediateStateSpec = serde_json::from_str(&json_false).unwrap();
        assert!(!round_false.u_cp_solved);

        spec.u_cp_solved = true;
        let json_true = serde_json::to_string(&spec).unwrap();
        assert!(json_true.contains(r#""u_cp_solved":true"#));
        let round_true: IntermediateStateSpec = serde_json::from_str(&json_true).unwrap();
        assert!(round_true.u_cp_solved);
    }

    #[test]
    fn validate_rejects_corner_co_multiset_with_null_u_corner() {
        let mut spec = make_base_spec();
        spec.corner_co_multiset = Some([0, 0, 0, 1]);
        spec.pieces.get_mut("DFR").unwrap().orient_offset = Some(2);
        spec.pieces.get_mut("UFR").unwrap().orient_offset = None;
        let err = spec.validate().unwrap_err();
        assert!(err.contains("corner_co_multiset"));
    }
}
