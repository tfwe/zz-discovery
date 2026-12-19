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

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct PieceSpec {
    pub piece: String,
    #[serde(default = "default_perm")]
    pub perm: String,
    #[serde(default)]
    pub orient_offset: u8,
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
                if ps.orient_offset >= 3 {
                    return Err(format!(
                        "Invalid orient_offset {} for corner {}",
                        ps.orient_offset, key
                    ));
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
                if ps.orient_offset >= 2 {
                    return Err(format!(
                        "Invalid orient_offset {} for edge {}",
                        ps.orient_offset, key
                    ));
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
            let dfr = &self.pieces["DFR"];
            if dfr.perm != "ignore" && self.dfr_virtual_twist == 0 {
                let sum: u32 = m.iter().map(|&x| x as u32).sum();
                if (sum + dfr.orient_offset as u32) % 3 != 0 {
                    return Err(format!(
                        "corner_co_multiset sum ({}) + DFR orient_offset ({}) must be 0 mod 3",
                        sum, dfr.orient_offset
                    ));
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
            match ps.perm.as_str() {
                "solved" => {
                    slot_mask = 1 << p;
                    orient_mask = 1 << ps.orient_offset;
                }
                "any" => {
                    slot_mask = 0b1_1111;
                    orient_mask = 1 << ps.orient_offset;
                }
                "subset" => {
                    for target in &ps.subset {
                        if let Some(idx) = corner_index(target) {
                            slot_mask |= 1 << idx;
                        }
                    }
                    orient_mask = 1 << ps.orient_offset;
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
            match ps.perm.as_str() {
                "solved" => {
                    slot_mask = 1 << p;
                    orient_mask = 1 << ps.orient_offset;
                }
                "any" => {
                    slot_mask = 0b1_1111;
                    orient_mask = 1 << ps.orient_offset;
                }
                "subset" => {
                    for target in &ps.subset {
                        if let Some(idx) = edge_index(target) {
                            slot_mask |= 1 << idx;
                        }
                    }
                    orient_mask = 1 << ps.orient_offset;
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
            Some(self.pieces["DFR"].orient_offset)
        } else {
            None
        };

        Ok(CompiledSpec {
            corner_allowed,
            edge_allowed,
            corner_co_multiset: self.corner_co_multiset,
            dfr_slot_co,
            dfr_virtual_twist: self.dfr_virtual_twist,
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
}

impl CompiledSpec {
    #[inline]
    pub fn matches(&self, state: &Cube5c5e) -> bool {
        if !state.is_f2l_minus_1_solved() {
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
