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

            let mut mask = 0u16;
            for slot in 0..5 {
                if (slot_mask & (1 << slot)) != 0 {
                    for o in 0..3 {
                        if (orient_mask & (1 << o)) != 0 {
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

        Ok(CompiledSpec {
            corner_allowed,
            edge_allowed,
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
}

impl CompiledSpec {
    #[inline]
    pub fn matches(&self, state: &Cube5c5e) -> bool {
        if !state.is_f2l_minus_1_solved() {
            return false;
        }
        for slot in 0..5 {
            let cp = state.cp[slot] as usize;
            let co = state.co[slot] as usize;
            if (self.corner_allowed[cp] & (1u16 << (slot * 3 + co))) == 0 {
                return false;
            }
            let ep = state.ep[slot] as usize;
            let eo = state.eo[slot] as usize;
            if (self.edge_allowed[ep] & (1u16 << (slot * 2 + eo))) == 0 {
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
