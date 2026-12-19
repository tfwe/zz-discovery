use std::collections::HashSet;

use serde::{Deserialize, Serialize};

use crate::cube::{
    corner_fwd_tables, edge_fwd_tables, Cube5c5e, Move, SearchMove, EO_STATE_COUNT,
    FULL_SPACE_SIZE,
};
use crate::cube3x3::Cube3x3;
use crate::enumerator::enumerate_spec;
use crate::solver3x3::{solve_step_3x3, solve_step_3x3_search};
use crate::spec::{CompiledSpec, IntermediateStateSpec};

#[cfg_attr(not(test), allow(dead_code))]
const BACKWARD_MAX_DEPTH: usize = 6;
#[cfg_attr(not(test), allow(dead_code))]
const BACKWARD_MAX_STATES_SMALL_TARGETS: usize = 260_000;
#[cfg_attr(not(test), allow(dead_code))]
const BACKWARD_MAX_STATES_LARGE_TARGETS: usize = 150_000;
#[allow(dead_code)]
const STAGE1_NODE_CAP: usize = 80_000;
const MAX_MACRO_DEPTH: usize = 12;

/// Verified F2L-1-preserving macro triggers covering U, R, D, F, L, B generator subsets.
/// Filtered dynamically at runtime to moves permitted by `step_gens`.
const MACRO_TRIGGERS: &[&str] = &[
    // <U>
    "U",
    "U'",
    "U2",
    // <R, U>
    "R U R'",
    "R U' R'",
    "R U2 R'",
    "R U R' U R U2 R'",
    "R U2 R' U' R U' R'",
    "R' U' R U' R' U2 R",
    "R' U2 R U R' U R",
    "R2 U R U R' U' R' U' R' U R'",
    "R U' R U R U R U' R' U' R2",
    // <R, U, D>
    "R' D' R U R' D R",
    "R' D' R U' R' D R",
    "R' D' R U2 R' D R",
    // <F, U>
    "F' U' F",
    "F' U F",
    "F' U2 F",
    // <R, F>
    "R' F R F'",
    "F R' F' R",
    // <R, U, F>
    "F R U R' U' F'",
    "F U R U' R' F'",
    "F R U' R' U' R U R' F'",
    "R U R' U' R' F R2 U' R' U' R U R' F'",
    "R U R' F' R U R' U' R' F R2 U' R'",
    // <R, U, L>
    "R U' L' U R' U' L",
    "L' U R U' L U R'",
    "R' U L' U2 R U' R' U2 R L",
    // <R, U, B>
    "B' R' U' R U B",
    "B' U' R' U R B",
];

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct SolveConfig {
    pub top_k: usize,
    pub slack: usize,
    pub max_depth: usize,
    pub max_nodes: usize,
}

impl Default for SolveConfig {
    fn default() -> Self {
        SolveConfig {
            top_k: 3,
            slack: 1,
            max_depth: 18,
            max_nodes: 10_000_000,
        }
    }
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct SolvedCase {
    pub cp: [u8; 5],
    pub co: [u8; 5],
    pub ep: [u8; 5],
    pub eo: [u8; 5],
    pub multiplicity: u32,
    pub algs: Vec<String>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct SolveSpecOutput {
    pub pruned: bool,
    pub step1_case_count: usize,
    pub step2_case_count: usize,
    pub step1_skip_rate: f64,
    pub step2_skip_rate: f64,
    pub step1_solved: Vec<SolvedCase>,
    pub step2_solved: Vec<SolvedCase>,
}

/// Parse face generator strings like `["R", "U", "D"]` into allowed HTM moves.
pub fn parse_generators(gens: &[String]) -> Result<Vec<Move>, String> {
    let mut seen = [false; 6];
    let mut moves = Vec::new();
    for g in gens {
        let face_idx = match g.as_str() {
            "U" => 0,
            "D" => 1,
            "R" => 2,
            "L" => 3,
            "F" => 4,
            "B" => 5,
            other => return Err(format!("Unsupported generator face: {:?}", other)),
        };
        if !seen[face_idx] {
            seen[face_idx] = true;
            moves.push(Move::ALL[face_idx * 3]);
            moves.push(Move::ALL[face_idx * 3 + 1]);
            moves.push(Move::ALL[face_idx * 3 + 2]);
        }
    }
    if moves.is_empty() {
        return Err("Generator list must not be empty".to_string());
    }
    Ok(moves)
}

/// Parse face generator strings including wide `"r"` (e.g. `["R", "U", "D", "r"]`).
pub fn parse_search_generators(gens: &[String]) -> Result<Vec<SearchMove>, String> {
    let mut seen_outer = [false; 6];
    let mut seen_r_wide = false;
    let mut moves = Vec::new();
    for g in gens {
        match g.as_str() {
            "r" => {
                if !seen_r_wide {
                    seen_r_wide = true;
                    moves.push(SearchMove::RWide);
                    moves.push(SearchMove::RWidePrime);
                    moves.push(SearchMove::RWide2);
                }
            }
            other => {
                let face_idx = match other {
                    "U" => 0,
                    "D" => 1,
                    "R" => 2,
                    "L" => 3,
                    "F" => 4,
                    "B" => 5,
                    bad => return Err(format!("Unsupported generator face: {:?}", bad)),
                };
                if !seen_outer[face_idx] {
                    seen_outer[face_idx] = true;
                    moves.push(SearchMove::Outer(Move::ALL[face_idx * 3]));
                    moves.push(SearchMove::Outer(Move::ALL[face_idx * 3 + 1]));
                    moves.push(SearchMove::Outer(Move::ALL[face_idx * 3 + 2]));
                }
            }
        }
    }
    if moves.is_empty() {
        return Err("Generator list must not be empty".to_string());
    }
    Ok(moves)
}

/// True iff every move in `moves` preserves edge orientation (no F or B moves).
pub fn is_eo_preserving_gens(moves: &[Move]) -> bool {
    moves.iter().all(|m| m.face_index() < 4)
}

/// Reconstruct an HTM move from `(face_idx, turns mod 4)`, returning `None` for identity.
#[inline]
fn move_from_face_turns(face_idx: u8, turns: u8) -> Option<Move> {
    let base = (face_idx as usize) * 3;
    match turns & 3 {
        0 => None,
        1 => Some(Move::ALL[base]),
        2 => Some(Move::ALL[base + 2]),
        _ => Some(Move::ALL[base + 1]),
    }
}

/// Simplify an HTM move sequence by merging adjacent same-face moves and
/// canonicalizing/cancelling adjacent commuting opposite faces (`U/D`, `R/L`, `F/B`).
fn simplify_moves(raw: &[Move]) -> Vec<Move> {
    let mut stack: Vec<Move> = Vec::with_capacity(raw.len());
    for &mv in raw {
        stack.push(mv);
        let mut idx = stack.len();
        while idx >= 2 {
            let a = stack[idx - 2];
            let b = stack[idx - 1];
            let fa = a.face_index();
            let fb = b.face_index();
            if fa == fb {
                if let Some(merged) = move_from_face_turns(fa, a.turns() + b.turns()) {
                    stack[idx - 2] = merged;
                    stack.remove(idx - 1);
                    idx -= 1;
                } else {
                    stack.drain((idx - 2)..idx);
                    idx -= 2;
                }
            } else if (fa / 2) == (fb / 2) && fa > fb {
                stack.swap(idx - 2, idx - 1);
                idx -= 1;
            } else {
                break;
            }
        }
    }
    stack
}

/// Fast active-only composition `a * b` assuming F2L-1 slots (`5..8`, `5..12`) are identity.
#[inline]
#[cfg_attr(not(test), allow(dead_code))]
fn compose_active_5c5e(a: &Cube5c5e, b: &Cube5c5e) -> Cube5c5e {
    let mut cp = [0u8, 1, 2, 3, 4, 5, 6, 7];
    let mut co = [0u8; 8];
    for i in 0..5 {
        let s = b.cp[i] as usize;
        cp[i] = a.cp[s];
        let sum = a.co[s] + b.co[i];
        co[i] = if sum >= 3 { sum - 3 } else { sum };
    }
    let mut ep = [0u8, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11];
    let mut eo = [0u8; 12];
    for i in 0..5 {
        let s = b.ep[i] as usize;
        ep[i] = a.ep[s];
        eo[i] = a.eo[s] ^ b.eo[i];
    }
    Cube5c5e { cp, co, ep, eo }
}

/// Fast mixing hash for packed 100-bit cube states.
#[inline]
#[cfg_attr(not(test), allow(dead_code))]
fn hash_u128(k: u128) -> usize {
    let mut x = (k as u64) ^ ((k >> 64) as u64).wrapping_mul(0x9e37_79b9_7f4a_7c15);
    x ^= x >> 30;
    x = x.wrapping_mul(0xbf58_476d_1ce4_e5b9);
    x ^= x >> 27;
    x = x.wrapping_mul(0x94d0_49bb_1331_11eb);
    x ^= x >> 31;
    x as usize
}

/// Flat open-addressing hash map storing exact backward distances for 100-bit packed cube states.
#[cfg_attr(not(test), allow(dead_code))]
struct CompactDistMap {
    keys: Vec<u128>,
    dists: Vec<u8>,
    mask: usize,
    len: usize,
}

#[cfg_attr(not(test), allow(dead_code))]
impl CompactDistMap {
    fn with_max_entries(max_entries: usize) -> Self {
        let cap = (max_entries.saturating_mul(2)).max(64).next_power_of_two();
        CompactDistMap {
            keys: vec![u128::MAX; cap],
            dists: vec![u8::MAX; cap],
            mask: cap - 1,
            len: 0,
        }
    }

    #[inline]
    fn len(&self) -> usize {
        self.len
    }

    #[inline]
    fn capacity(&self) -> usize {
        self.mask + 1
    }

    #[inline]
    fn insert_if_absent(&mut self, key: u128, dist: u8) -> bool {
        debug_assert_ne!(key, u128::MAX);
        let mut slot = hash_u128(key) & self.mask;
        loop {
            let existing = self.keys[slot];
            if existing == key {
                return false;
            }
            if existing == u128::MAX {
                self.keys[slot] = key;
                self.dists[slot] = dist;
                self.len += 1;
                return true;
            }
            slot = (slot + 1) & self.mask;
        }
    }

    #[inline]
    fn get(&self, key: u128) -> Option<u8> {
        let mut slot = hash_u128(key) & self.mask;
        loop {
            let existing = self.keys[slot];
            if existing == key {
                return Some(self.dists[slot]);
            }
            if existing == u128::MAX {
                return None;
            }
            slot = (slot + 1) & self.mask;
        }
    }
}

/// Bounded complete-layer backward BFS table from the target state set.
/// Every state within distance `<= back_depth` is guaranteed to be present with its exact optimal distance.
#[cfg_attr(not(test), allow(dead_code))]
struct BackwardTable {
    map: CompactDistMap,
    back_depth: usize,
}

#[cfg_attr(not(test), allow(dead_code))]
impl BackwardTable {
    fn build(
        targets: &[Cube5c5e],
        moves: &[Move],
        max_depth: usize,
        max_states: usize,
        query_keys: &[u128],
        slack: usize,
    ) -> Self {
        let cap_target = max_states.max(targets.len().saturating_add(16));
        let mut map = CompactDistMap::with_max_entries(cap_target);
        let mut curr: Vec<(u128, u8)> = Vec::with_capacity(targets.len().min(65_536));
        let mut next: Vec<(u128, u8)> = Vec::new();
        let inv_moves: Vec<(u8, Move)> = moves
            .iter()
            .map(|&m| (m.face_index(), m.inverse()))
            .collect();

        for t in targets {
            let k = t.pack_u128();
            if map.insert_if_absent(k, 0) {
                curr.push((k, 255));
            }
        }

        let mut back_depth = 0usize;
        let load_limit = map.capacity() / 2;
        let max_entries = max_states.min(load_limit);

        for d in 0..max_depth {
            if curr.is_empty() {
                break;
            }
            if !query_keys.is_empty() {
                let mut all_covered = true;
                for &qk in query_keys {
                    match map.get(qk) {
                        Some(dist) if (dist as usize) + slack <= d => {}
                        _ => {
                            all_covered = false;
                            break;
                        }
                    }
                }
                if all_covered {
                    break;
                }
            }

            let branching = if d == 0 {
                inv_moves.len()
            } else {
                inv_moves.len().saturating_sub(3).max(1)
            };
            let projected = map.len().saturating_add(curr.len().saturating_mul(branching));
            if projected > max_entries {
                break;
            }

            next.clear();
            let nd = (d + 1) as u8;
            let mut aborted = false;

            'layer: for &(cur_key, last_face) in &curr {
                let state = Cube5c5e::unpack_u128(cur_key);
                for &(face, inv_mv) in &inv_moves {
                    if face == last_face {
                        continue;
                    }
                    if map.len() >= load_limit {
                        aborted = true;
                        break 'layer;
                    }
                    let pred = state.apply_move(inv_mv);
                    let pk = pred.pack_u128();
                    if map.insert_if_absent(pk, nd) {
                        next.push((pk, face));
                    }
                }
            }

            if aborted {
                break;
            }
            back_depth = d + 1;
            std::mem::swap(&mut curr, &mut next);
        }

        BackwardTable { map, back_depth }
    }

    #[inline]
    fn get(&self, key: u128) -> Option<u8> {
        self.map.get(key)
    }
}

/// Partial permutation ranking for `K` distinct slots drawn from `0..N`.
#[inline]
#[cfg_attr(not(test), allow(dead_code))]
fn partial_perm_rank<const N: usize, const K: usize>(slots: &[u8; K], mults: &[u32; K]) -> u32 {
    let mut used = 0u16;
    let mut rank = 0u32;
    for i in 0..K {
        let s = slots[i];
        let mask = (1u16 << s) - 1;
        let digit = ((!used) & mask).count_ones();
        rank += digit * mults[i];
        used |= 1u16 << s;
    }
    rank
}

#[inline]
#[cfg_attr(not(test), allow(dead_code))]
fn partial_perm_unrank<const N: usize, const K: usize>(mut rank: u32, mults: &[u32; K]) -> [u8; K] {
    let mut used = 0u16;
    let mut out = [0u8; K];
    for i in 0..K {
        let target = rank / mults[i];
        rank %= mults[i];
        let mut seen = 0u32;
        for s in 0..N {
            let bit = 1u16 << s;
            if (used & bit) == 0 {
                if seen == target {
                    out[i] = s as u8;
                    used |= bit;
                    break;
                }
                seen += 1;
            }
        }
    }
    out
}

#[cfg_attr(not(test), allow(dead_code))]
const C4_MULTS: [u32; 4] = [210, 30, 5, 1]; // 8*7*6*5 = 1,680
#[cfg_attr(not(test), allow(dead_code))]
const C4_ORI_SIZE: usize = 1_680 * 81; // 136,080

#[cfg_attr(not(test), allow(dead_code))]
const C5_MULTS: [u32; 5] = [840, 120, 20, 4, 1]; // 8*7*6*5*4 = 6,720
#[cfg_attr(not(test), allow(dead_code))]
const C5_ORI_SIZE: usize = 6_720 * 243; // 1,632,960

#[cfg_attr(not(test), allow(dead_code))]
const E5_MULTS: [u32; 5] = [7920, 720, 72, 8, 1]; // 12*11*10*9*8 = 95,040
#[cfg_attr(not(test), allow(dead_code))]
const E5_SIZE: usize = 95_040;

#[cfg_attr(not(test), allow(dead_code))]
const E4_MULTS: [u32; 4] = [990, 90, 9, 1]; // 12*11*10*9 = 11,880
#[cfg_attr(not(test), allow(dead_code))]
const E4_EO_SIZE: usize = 11_880 * 16; // 190,080

#[inline]
#[cfg_attr(not(test), allow(dead_code))]
fn corner_positions_oris(s: &Cube5c5e) -> ([u8; 8], [u8; 8]) {
    let mut pos = [0u8; 8];
    let mut ori = [0u8; 8];
    for slot in 0..8 {
        let p = s.cp[slot] as usize;
        pos[p] = slot as u8;
        ori[p] = s.co[slot];
    }
    (pos, ori)
}

#[inline]
#[cfg_attr(not(test), allow(dead_code))]
fn edge_positions_oris(s: &Cube5c5e) -> ([u8; 12], [u8; 12]) {
    let mut pos = [0u8; 12];
    let mut ori = [0u8; 12];
    for slot in 0..12 {
        let p = s.ep[slot] as usize;
        pos[p] = slot as u8;
        ori[p] = s.eo[slot];
    }
    (pos, ori)
}

#[cfg_attr(not(test), allow(dead_code))]
struct Corner4Table {
    pieces: [usize; 4],
    dist: Vec<u8>,
}

#[cfg_attr(not(test), allow(dead_code))]
impl Corner4Table {
    fn build(pieces: [usize; 4], targets: &[Cube5c5e], moves: &[Move]) -> Self {
        let (fwd_slot, fwd_delta) = corner_fwd_tables();
        let inv_indices: Vec<usize> = moves.iter().map(|m| m.inverse().index()).collect();
        let mut dist = vec![u8::MAX; C4_ORI_SIZE];
        let mut queue: Vec<u32> = Vec::with_capacity(C4_ORI_SIZE / 4);

        for t in targets {
            let (pos, ori) = corner_positions_oris(t);
            let slots = [
                pos[pieces[0]],
                pos[pieces[1]],
                pos[pieces[2]],
                pos[pieces[3]],
            ];
            let oris = [
                ori[pieces[0]],
                ori[pieces[1]],
                ori[pieces[2]],
                ori[pieces[3]],
            ];
            let idx = Self::encode(&slots, &oris);
            if dist[idx as usize] == u8::MAX {
                dist[idx as usize] = 0;
                queue.push(idx);
            }
        }

        let mut head = 0usize;
        while head < queue.len() {
            let cur = queue[head];
            head += 1;
            let nd = dist[cur as usize].saturating_add(1);

            let ori_code = cur % 81;
            let perm_code = cur / 81;
            let slots = partial_perm_unrank::<8, 4>(perm_code, &C4_MULTS);
            let oris = [
                ((ori_code / 27) % 3) as u8,
                ((ori_code / 9) % 3) as u8,
                ((ori_code / 3) % 3) as u8,
                (ori_code % 3) as u8,
            ];

            for &mi in &inv_indices {
                let mut ns = [0u8; 4];
                let mut no = [0u8; 4];
                for k in 0..4 {
                    let s = slots[k] as usize;
                    ns[k] = fwd_slot[mi][s];
                    no[k] = (oris[k] + fwd_delta[mi][s]) % 3;
                }
                let next_idx = Self::encode(&ns, &no);
                if dist[next_idx as usize] == u8::MAX {
                    dist[next_idx as usize] = nd;
                    queue.push(next_idx);
                }
            }
        }

        Corner4Table { pieces, dist }
    }

    #[inline]
    fn encode(slots: &[u8; 4], oris: &[u8; 4]) -> u32 {
        let perm = partial_perm_rank::<8, 4>(slots, &C4_MULTS);
        let ori = (((oris[0] as u32) * 3 + oris[1] as u32) * 3 + oris[2] as u32) * 3
            + oris[3] as u32;
        perm * 81 + ori
    }

    #[inline]
    fn lookup(&self, pos: &[u8; 8], ori: &[u8; 8]) -> u8 {
        let slots = [
            pos[self.pieces[0]],
            pos[self.pieces[1]],
            pos[self.pieces[2]],
            pos[self.pieces[3]],
        ];
        let oris = [
            ori[self.pieces[0]],
            ori[self.pieces[1]],
            ori[self.pieces[2]],
            ori[self.pieces[3]],
        ];
        self.dist[Self::encode(&slots, &oris) as usize]
    }
}

#[cfg_attr(not(test), allow(dead_code))]
struct Corner5Table {
    pieces: [usize; 5],
    dist: Vec<u8>,
}

#[cfg_attr(not(test), allow(dead_code))]
impl Corner5Table {
    fn build(pieces: [usize; 5], targets: &[Cube5c5e], moves: &[Move]) -> Self {
        let (fwd_slot, fwd_delta) = corner_fwd_tables();
        let inv_indices: Vec<usize> = moves.iter().map(|m| m.inverse().index()).collect();
        let mut dist = vec![u8::MAX; C5_ORI_SIZE];
        let mut queue: Vec<u32> = Vec::with_capacity(C5_ORI_SIZE / 4);

        for t in targets {
            let (pos, ori) = corner_positions_oris(t);
            let slots = [
                pos[pieces[0]],
                pos[pieces[1]],
                pos[pieces[2]],
                pos[pieces[3]],
                pos[pieces[4]],
            ];
            let oris = [
                ori[pieces[0]],
                ori[pieces[1]],
                ori[pieces[2]],
                ori[pieces[3]],
                ori[pieces[4]],
            ];
            let idx = Self::encode(&slots, &oris);
            if dist[idx as usize] == u8::MAX {
                dist[idx as usize] = 0;
                queue.push(idx);
            }
        }

        let mut head = 0usize;
        while head < queue.len() {
            let cur = queue[head];
            head += 1;
            let nd = dist[cur as usize].saturating_add(1);

            let ori_code = cur % 243;
            let perm_code = cur / 243;
            let slots = partial_perm_unrank::<8, 5>(perm_code, &C5_MULTS);
            let mut r = ori_code;
            let o4 = (r % 3) as u8;
            r /= 3;
            let o3 = (r % 3) as u8;
            r /= 3;
            let o2 = (r % 3) as u8;
            r /= 3;
            let o1 = (r % 3) as u8;
            let o0 = (r / 3) as u8;
            let oris = [o0, o1, o2, o3, o4];

            for &mi in &inv_indices {
                let mut ns = [0u8; 5];
                let mut no = [0u8; 5];
                for k in 0..5 {
                    let s = slots[k] as usize;
                    ns[k] = fwd_slot[mi][s];
                    let sum = oris[k] + fwd_delta[mi][s];
                    no[k] = if sum >= 3 { sum - 3 } else { sum };
                }
                let next_idx = Self::encode(&ns, &no);
                if dist[next_idx as usize] == u8::MAX {
                    dist[next_idx as usize] = nd;
                    queue.push(next_idx);
                }
            }
        }

        Corner5Table { pieces, dist }
    }

    #[inline]
    fn encode(slots: &[u8; 5], oris: &[u8; 5]) -> u32 {
        let perm = partial_perm_rank::<8, 5>(slots, &C5_MULTS);
        let ori = ((((oris[0] as u32) * 3 + oris[1] as u32) * 3 + oris[2] as u32) * 3
            + oris[3] as u32)
            * 3
            + oris[4] as u32;
        perm * 243 + ori
    }

    #[inline]
    fn lookup(&self, pos: &[u8; 8], ori: &[u8; 8]) -> u8 {
        let slots = [
            pos[self.pieces[0]],
            pos[self.pieces[1]],
            pos[self.pieces[2]],
            pos[self.pieces[3]],
            pos[self.pieces[4]],
        ];
        let oris = [
            ori[self.pieces[0]],
            ori[self.pieces[1]],
            ori[self.pieces[2]],
            ori[self.pieces[3]],
            ori[self.pieces[4]],
        ];
        self.dist[Self::encode(&slots, &oris) as usize]
    }
}

#[cfg_attr(not(test), allow(dead_code))]
struct Edge5PermTable {
    pieces: [usize; 5],
    dist: Vec<u8>,
}

#[cfg_attr(not(test), allow(dead_code))]
impl Edge5PermTable {
    fn build(pieces: [usize; 5], targets: &[Cube5c5e], moves: &[Move]) -> Self {
        let (fwd_slot, _) = edge_fwd_tables();
        let inv_indices: Vec<usize> = moves.iter().map(|m| m.inverse().index()).collect();
        let mut dist = vec![u8::MAX; E5_SIZE];
        let mut queue: Vec<u32> = Vec::with_capacity(E5_SIZE / 4);

        for t in targets {
            let (pos, _) = edge_positions_oris(t);
            let slots = [
                pos[pieces[0]],
                pos[pieces[1]],
                pos[pieces[2]],
                pos[pieces[3]],
                pos[pieces[4]],
            ];
            let idx = partial_perm_rank::<12, 5>(&slots, &E5_MULTS);
            if dist[idx as usize] == u8::MAX {
                dist[idx as usize] = 0;
                queue.push(idx);
            }
        }

        let mut head = 0usize;
        while head < queue.len() {
            let cur = queue[head];
            head += 1;
            let nd = dist[cur as usize].saturating_add(1);
            let slots = partial_perm_unrank::<12, 5>(cur, &E5_MULTS);

            for &mi in &inv_indices {
                let ns = [
                    fwd_slot[mi][slots[0] as usize],
                    fwd_slot[mi][slots[1] as usize],
                    fwd_slot[mi][slots[2] as usize],
                    fwd_slot[mi][slots[3] as usize],
                    fwd_slot[mi][slots[4] as usize],
                ];
                let next_idx = partial_perm_rank::<12, 5>(&ns, &E5_MULTS);
                if dist[next_idx as usize] == u8::MAX {
                    dist[next_idx as usize] = nd;
                    queue.push(next_idx);
                }
            }
        }

        Edge5PermTable { pieces, dist }
    }

    #[inline]
    fn lookup(&self, pos: &[u8; 12]) -> u8 {
        let slots = [
            pos[self.pieces[0]],
            pos[self.pieces[1]],
            pos[self.pieces[2]],
            pos[self.pieces[3]],
            pos[self.pieces[4]],
        ];
        self.dist[partial_perm_rank::<12, 5>(&slots, &E5_MULTS) as usize]
    }
}

#[cfg_attr(not(test), allow(dead_code))]
struct Edge4EoTable {
    pieces: [usize; 4],
    dist: Vec<u8>,
}

#[cfg_attr(not(test), allow(dead_code))]
impl Edge4EoTable {
    fn build(pieces: [usize; 4], targets: &[Cube5c5e], moves: &[Move]) -> Self {
        let (fwd_slot, fwd_delta) = edge_fwd_tables();
        let inv_indices: Vec<usize> = moves.iter().map(|m| m.inverse().index()).collect();
        let mut dist = vec![u8::MAX; E4_EO_SIZE];
        let mut queue: Vec<u32> = Vec::with_capacity(E4_EO_SIZE / 4);

        for t in targets {
            let (pos, ori) = edge_positions_oris(t);
            let slots = [
                pos[pieces[0]],
                pos[pieces[1]],
                pos[pieces[2]],
                pos[pieces[3]],
            ];
            let oris = [
                ori[pieces[0]],
                ori[pieces[1]],
                ori[pieces[2]],
                ori[pieces[3]],
            ];
            let idx = Self::encode(&slots, &oris);
            if dist[idx as usize] == u8::MAX {
                dist[idx as usize] = 0;
                queue.push(idx);
            }
        }

        let mut head = 0usize;
        while head < queue.len() {
            let cur = queue[head];
            head += 1;
            let nd = dist[cur as usize].saturating_add(1);

            let eo_code = cur & 15;
            let perm_code = cur >> 4;
            let slots = partial_perm_unrank::<12, 4>(perm_code, &E4_MULTS);
            let oris = [
                ((eo_code >> 3) & 1) as u8,
                ((eo_code >> 2) & 1) as u8,
                ((eo_code >> 1) & 1) as u8,
                (eo_code & 1) as u8,
            ];

            for &mi in &inv_indices {
                let mut ns = [0u8; 4];
                let mut no = [0u8; 4];
                for k in 0..4 {
                    let s = slots[k] as usize;
                    ns[k] = fwd_slot[mi][s];
                    no[k] = oris[k] ^ fwd_delta[mi][s];
                }
                let next_idx = Self::encode(&ns, &no);
                if dist[next_idx as usize] == u8::MAX {
                    dist[next_idx as usize] = nd;
                    queue.push(next_idx);
                }
            }
        }

        Edge4EoTable { pieces, dist }
    }

    #[inline]
    fn encode(slots: &[u8; 4], oris: &[u8; 4]) -> u32 {
        let perm = partial_perm_rank::<12, 4>(slots, &E4_MULTS);
        let eo = ((oris[0] as u32) << 3)
            | ((oris[1] as u32) << 2)
            | ((oris[2] as u32) << 1)
            | (oris[3] as u32);
        (perm << 4) | eo
    }

    #[inline]
    fn lookup(&self, pos: &[u8; 12], ori: &[u8; 12]) -> u8 {
        let slots = [
            pos[self.pieces[0]],
            pos[self.pieces[1]],
            pos[self.pieces[2]],
            pos[self.pieces[3]],
        ];
        let oris = [
            ori[self.pieces[0]],
            ori[self.pieces[1]],
            ori[self.pieces[2]],
            ori[self.pieces[3]],
        ];
        self.dist[Self::encode(&slots, &oris) as usize]
    }
}

enum StepPdb {
    EoPreserving {
        c01234: Corner5Table,
        c4567: Corner4Table,
        e01234: Edge5PermTable,
        e4789b: Edge5PermTable,
        e568ab: Edge5PermTable,
    },
    NonEo {
        c01234: Corner5Table,
        c4567: Corner4Table,
        e0123: Edge4EoTable,
        e4567: Edge4EoTable,
        e89ab: Edge4EoTable,
    },
}

#[cfg_attr(not(test), allow(dead_code))]
struct StepSolver {
    moves: Vec<Move>,
    backward: BackwardTable,
    pdb: StepPdb,
}

#[cfg_attr(not(test), allow(dead_code))]
impl StepSolver {
    #[cfg(test)]
    fn build(targets: &[Cube5c5e], moves: Vec<Move>) -> Self {
        Self::build_with_queries(targets, moves, &[], 0)
    }

    fn build_with_queries(
        targets: &[Cube5c5e],
        moves: Vec<Move>,
        query_keys: &[u128],
        slack: usize,
    ) -> Self {
        let max_states = if targets.len() <= 16 {
            BACKWARD_MAX_STATES_SMALL_TARGETS
        } else {
            BACKWARD_MAX_STATES_LARGE_TARGETS
        };
        let backward = BackwardTable::build(
            targets,
            &moves,
            BACKWARD_MAX_DEPTH,
            max_states,
            query_keys,
            slack,
        );

        let c01234 = Corner5Table::build([0, 1, 2, 3, 4], targets, &moves);
        let c4567 = Corner4Table::build([4, 5, 6, 7], targets, &moves);

        let pdb = if is_eo_preserving_gens(&moves) {
            let e01234 = Edge5PermTable::build([0, 1, 2, 3, 4], targets, &moves);
            let e4789b = Edge5PermTable::build([4, 7, 8, 9, 11], targets, &moves);
            let e568ab = Edge5PermTable::build([5, 6, 8, 10, 11], targets, &moves);
            StepPdb::EoPreserving {
                c01234,
                c4567,
                e01234,
                e4789b,
                e568ab,
            }
        } else {
            let e0123 = Edge4EoTable::build([0, 1, 2, 3], targets, &moves);
            let e4567 = Edge4EoTable::build([4, 5, 6, 7], targets, &moves);
            let e89ab = Edge4EoTable::build([8, 9, 10, 11], targets, &moves);
            StepPdb::NonEo {
                c01234,
                c4567,
                e0123,
                e4567,
                e89ab,
            }
        };

        StepSolver {
            moves,
            backward,
            pdb,
        }
    }

    #[inline]
    fn heuristic(&self, state: &Cube5c5e) -> u8 {
        let (cpos, cori) = corner_positions_oris(state);
        match &self.pdb {
            StepPdb::EoPreserving {
                c01234,
                c4567,
                e01234,
                e4789b,
                e568ab,
            } => {
                let (epos, _) = edge_positions_oris(state);
                let mut h = c01234.lookup(&cpos, &cori);
                h = h.max(c4567.lookup(&cpos, &cori));
                h = h.max(e01234.lookup(&epos));
                h = h.max(e4789b.lookup(&epos));
                h = h.max(e568ab.lookup(&epos));
                h
            }
            StepPdb::NonEo {
                c01234,
                c4567,
                e0123,
                e4567,
                e89ab,
            } => {
                let (epos, eori) = edge_positions_oris(state);
                let mut h = c01234.lookup(&cpos, &cori);
                h = h.max(c4567.lookup(&cpos, &cori));
                h = h.max(e0123.lookup(&epos, &eori));
                h = h.max(e4567.lookup(&epos, &eori));
                h = h.max(e89ab.lookup(&epos, &eori));
                h
            }
        }
    }

    /// Solve `start` into any state satisfying `is_target`, returning up to `cfg.top_k`
    /// distinct, verified algorithm strings via Bidirectional Meet-in-the-Middle IDA*.
    #[cfg(test)]
    fn solve_case<F>(&self, start: Cube5c5e, cfg: &SolveConfig, is_target: &F) -> Vec<String>
    where
        F: Fn(&Cube5c5e) -> bool,
    {
        self.solve_case_with_node_cap(start, cfg, is_target, cfg.max_nodes)
    }

    fn solve_case_with_node_cap<F>(
        &self,
        start: Cube5c5e,
        cfg: &SolveConfig,
        is_target: &F,
        node_cap: usize,
    ) -> Vec<String>
    where
        F: Fn(&Cube5c5e) -> bool,
    {
        if cfg.top_k == 0 {
            return Vec::new();
        }
        if is_target(&start) {
            return vec![String::new()];
        }

        let start_key = start.pack_u128();
        let start_bound = if let Some(d0) = self.backward.get(start_key) {
            d0 as usize
        } else {
            let h0 = self.heuristic(&start);
            if h0 == u8::MAX {
                return Vec::new();
            }
            (h0 as usize).max(self.backward.back_depth + 1)
        };

        let mut solutions: Vec<String> = Vec::new();
        let mut seen: HashSet<String> = HashSet::new();
        let mut path: Vec<Move> = Vec::with_capacity(cfg.max_depth);
        let mut nodes: usize = 0;
        let mut opt_depth: Option<usize> = None;

        let mut bound = start_bound;
        while bound <= cfg.max_depth {
            if let Some(opt) = opt_depth {
                if bound > opt + cfg.slack {
                    break;
                }
            }
            self.dfs(
                start,
                0,
                bound,
                255,
                &mut path,
                &mut nodes,
                node_cap,
                cfg,
                &start,
                is_target,
                &mut opt_depth,
                &mut solutions,
                &mut seen,
            );
            if solutions.len() >= cfg.top_k || nodes >= node_cap {
                break;
            }
            bound += 1;
        }

        solutions
    }

    #[allow(clippy::too_many_arguments)]
    fn dfs<F>(
        &self,
        state: Cube5c5e,
        depth: usize,
        bound: usize,
        last_face: u8,
        path: &mut Vec<Move>,
        nodes: &mut usize,
        node_cap: usize,
        cfg: &SolveConfig,
        start: &Cube5c5e,
        is_target: &F,
        opt_depth: &mut Option<usize>,
        solutions: &mut Vec<String>,
        seen: &mut HashSet<String>,
    ) where
        F: Fn(&Cube5c5e) -> bool,
    {
        if solutions.len() >= cfg.top_k || *nodes >= node_cap {
            return;
        }

        let rem = bound - depth;
        if rem <= self.backward.back_depth {
            self.extract_suffix(
                state,
                rem,
                last_face,
                path,
                nodes,
                node_cap,
                cfg,
                start,
                is_target,
                opt_depth,
                solutions,
                seen,
            );
            return;
        }

        *nodes += 1;
        let h = self.heuristic(&state);
        if h == u8::MAX || (h as usize) > rem {
            return;
        }

        for &mv in &self.moves {
            let f = mv.face_index();
            // Prune same-face repeats and enforce canonical order on opposite pairs (U/D, R/L, F/B).
            if f == last_face {
                continue;
            }
            if (f & 1) == 0 && last_face == f + 1 {
                continue;
            }
            path.push(mv);
            let next = state.apply_move(mv);
            self.dfs(
                next,
                depth + 1,
                bound,
                f,
                path,
                nodes,
                node_cap,
                cfg,
                start,
                is_target,
                opt_depth,
                solutions,
                seen,
            );
            path.pop();
            if solutions.len() >= cfg.top_k || *nodes >= node_cap {
                return;
            }
        }
    }

    #[allow(clippy::too_many_arguments)]
    fn extract_suffix<F>(
        &self,
        state: Cube5c5e,
        rem: usize,
        last_face: u8,
        path: &mut Vec<Move>,
        nodes: &mut usize,
        node_cap: usize,
        cfg: &SolveConfig,
        start: &Cube5c5e,
        is_target: &F,
        opt_depth: &mut Option<usize>,
        solutions: &mut Vec<String>,
        seen: &mut HashSet<String>,
    ) where
        F: Fn(&Cube5c5e) -> bool,
    {
        if solutions.len() >= cfg.top_k || *nodes >= node_cap {
            return;
        }

        if rem == 0 {
            if is_target(&state) {
                let alg = path
                    .iter()
                    .map(Move::as_str)
                    .collect::<Vec<_>>()
                    .join(" ");
                if !seen.contains(&alg) {
                    if let Ok(end) = start.apply_alg(&alg) {
                        if is_target(&end) {
                            if opt_depth.is_none() {
                                *opt_depth = Some(path.len());
                            }
                            seen.insert(alg.clone());
                            solutions.push(alg);
                        }
                    }
                }
            }
            return;
        }

        let d = match self.backward.get(state.pack_u128()) {
            Some(d) => d as usize,
            None => return,
        };
        if d > rem {
            return;
        }

        *nodes += 1;
        for &mv in &self.moves {
            let f = mv.face_index();
            if f == last_face {
                continue;
            }
            if (f & 1) == 0 && last_face == f + 1 {
                continue;
            }
            let next = state.apply_move(mv);
            if rem == 1 {
                if !is_target(&next) {
                    continue;
                }
            } else {
                match self.backward.get(next.pack_u128()) {
                    Some(nd) if (nd as usize) <= rem - 1 => {}
                    _ => continue,
                }
            }
            path.push(mv);
            self.extract_suffix(
                next,
                rem - 1,
                f,
                path,
                nodes,
                node_cap,
                cfg,
                start,
                is_target,
                opt_depth,
                solutions,
                seen,
            );
            path.pop();
            if solutions.len() >= cfg.top_k || *nodes >= node_cap {
                return;
            }
        }
    }
}

struct MacroTrigger {
    moves: Vec<Move>,
    state: Cube5c5e,
    inv_state: Cube5c5e,
}

/// Flat multi-source backward BFS table over the exact 5c/5e subspace:
/// - `EO_STATE_COUNT` (`583_200` bytes) when EO-preserving.
/// - `FULL_SPACE_SIZE` (`9_331_200` bytes, ~9.3 MB) when non-EO moves (`F`/`B`) are allowed.
struct MacroBfsTable {
    eo_only: bool,
    triggers: Vec<MacroTrigger>,
    dist: Vec<u8>,
}

impl MacroBfsTable {
    fn build(
        targets: &[Cube5c5e],
        allowed_moves: &[Move],
        unsolved_states: &[Cube5c5e],
    ) -> Self {
        let eo_only = is_eo_preserving_gens(allowed_moves)
            && unsolved_states.iter().all(|s| s.is_eo_f2l_minus_1());

        let mut face_allowed = [false; 6];
        for mv in allowed_moves {
            face_allowed[mv.face_index() as usize] = true;
        }

        let mut triggers: Vec<MacroTrigger> = Vec::new();
        for &alg in MACRO_TRIGGERS {
            let mut moves = Vec::new();
            let mut ok = true;
            for tok in alg.split_ascii_whitespace() {
                match Move::from_str(tok) {
                    Ok(mv) if face_allowed[mv.face_index() as usize] => moves.push(mv),
                    _ => {
                        ok = false;
                        break;
                    }
                }
            }
            if !ok || moves.is_empty() {
                continue;
            }
            let mut state = Cube5c5e::solved();
            for &mv in &moves {
                state = state.apply_move(mv);
            }
            if !state.is_f2l_minus_1_solved() {
                continue;
            }
            if eo_only && !state.is_eo_f2l_minus_1() {
                continue;
            }
            let inv_state = state.inverse();
            triggers.push(MacroTrigger {
                moves,
                state,
                inv_state,
            });
        }

        let space_size = if eo_only {
            EO_STATE_COUNT
        } else {
            FULL_SPACE_SIZE
        };
        let mut dist = vec![u8::MAX; space_size];
        let mut curr: Vec<u32> = Vec::with_capacity(targets.len().max(64));
        let mut next: Vec<u32> = Vec::new();

        for t in targets {
            if !t.is_f2l_minus_1_solved() {
                continue;
            }
            if eo_only && !t.is_eo_f2l_minus_1() {
                continue;
            }
            let idx = if eo_only {
                t.rank_eo()
            } else {
                t.rank_full()
            };
            if dist[idx as usize] == u8::MAX {
                dist[idx as usize] = 0;
                curr.push(idx);
            }
        }

        let query_ranks: Vec<u32> = unsolved_states
            .iter()
            .filter(|s| {
                if eo_only {
                    s.is_eo_f2l_minus_1()
                } else {
                    s.is_f2l_minus_1_solved()
                }
            })
            .map(|s| {
                if eo_only {
                    s.rank_eo()
                } else {
                    s.rank_full()
                }
            })
            .collect();

        for d in 0..MAX_MACRO_DEPTH {
            if curr.is_empty() {
                break;
            }
            if !query_ranks.is_empty()
                && query_ranks.iter().all(|&r| dist[r as usize] != u8::MAX)
            {
                break;
            }

            next.clear();
            let nd = (d + 1) as u8;
            for &cur_idx in &curr {
                let cur_state = if eo_only {
                    Cube5c5e::unrank_eo(cur_idx)
                } else {
                    Cube5c5e::unrank_full(cur_idx)
                };
                for tr in &triggers {
                    let pred = compose_active_5c5e(&cur_state, &tr.inv_state);
                    let p_idx = if eo_only {
                        pred.rank_eo()
                    } else {
                        pred.rank_full()
                    };
                    if dist[p_idx as usize] == u8::MAX {
                        dist[p_idx as usize] = nd;
                        next.push(p_idx);
                    }
                }
            }
            std::mem::swap(&mut curr, &mut next);
        }

        MacroBfsTable {
            eo_only,
            triggers,
            dist,
        }
    }

    #[inline]
    fn rank(&self, state: &Cube5c5e) -> u32 {
        if self.eo_only {
            state.rank_eo()
        } else {
            state.rank_full()
        }
    }

    fn extract_macro_algs<F>(
        &self,
        start: Cube5c5e,
        cfg: &SolveConfig,
        is_target: &F,
    ) -> Vec<String>
    where
        F: Fn(&Cube5c5e) -> bool,
    {
        if cfg.top_k == 0 {
            return Vec::new();
        }
        if is_target(&start) {
            return vec![String::new()];
        }
        if self.eo_only {
            if !start.is_eo_f2l_minus_1() {
                return Vec::new();
            }
        } else if !start.is_f2l_minus_1_solved() {
            return Vec::new();
        }

        let d0 = self.dist[self.rank(&start) as usize];
        if d0 == u8::MAX {
            return Vec::new();
        }

        let max_raw_paths = (cfg.top_k * 6).max(12);
        let max_visits = 4_000usize;
        let mut seen: HashSet<String> = HashSet::new();
        let mut candidates: Vec<(usize, String)> = Vec::new();
        let mut path: Vec<usize> = Vec::with_capacity(d0 as usize + 1);

        // Pass 1: strictly descending macro distance.
        let mut visits = 0usize;
        self.walk_macro(
            start,
            d0 as usize,
            0,
            &mut path,
            &mut visits,
            max_visits,
            max_raw_paths,
            &start,
            is_target,
            &mut seen,
            &mut candidates,
        );

        // Pass 2: if fewer than `top_k` distinct verified algs found, allow 1 non-decreasing step.
        if candidates.len() < cfg.top_k {
            let mut visits2 = 0usize;
            path.clear();
            self.walk_macro(
                start,
                d0 as usize,
                1,
                &mut path,
                &mut visits2,
                max_visits,
                max_raw_paths,
                &start,
                is_target,
                &mut seen,
                &mut candidates,
            );
        }

        candidates.sort_by(|a, b| a.0.cmp(&b.0).then_with(|| a.1.cmp(&b.1)));
        candidates
            .into_iter()
            .take(cfg.top_k)
            .map(|(_, alg)| alg)
            .collect()
    }

    #[allow(clippy::too_many_arguments)]
    fn walk_macro<F>(
        &self,
        state: Cube5c5e,
        rem_dist: usize,
        slack_left: usize,
        path: &mut Vec<usize>,
        visits: &mut usize,
        max_visits: usize,
        max_candidates: usize,
        start: &Cube5c5e,
        is_target: &F,
        seen: &mut HashSet<String>,
        candidates: &mut Vec<(usize, String)>,
    ) where
        F: Fn(&Cube5c5e) -> bool,
    {
        if candidates.len() >= max_candidates || *visits >= max_visits {
            return;
        }
        *visits += 1;

        if rem_dist == 0 {
            let mut raw_moves: Vec<Move> = Vec::new();
            for &ti in path.iter() {
                raw_moves.extend_from_slice(&self.triggers[ti].moves);
            }
            let simplified = simplify_moves(&raw_moves);
            let alg = simplified
                .iter()
                .map(Move::as_str)
                .collect::<Vec<_>>()
                .join(" ");
            if !seen.contains(&alg) {
                if let Ok(end) = start.apply_alg(&alg) {
                    if is_target(&end) {
                        seen.insert(alg.clone());
                        candidates.push((simplified.len(), alg));
                    }
                }
            }
            return;
        }

        for (ti, tr) in self.triggers.iter().enumerate() {
            let next = compose_active_5c5e(&state, &tr.state);
            let nd = self.dist[self.rank(&next) as usize];
            if nd == u8::MAX {
                continue;
            }
            let nd_u = nd as usize;
            if nd_u == rem_dist - 1 {
                path.push(ti);
                self.walk_macro(
                    next,
                    nd_u,
                    slack_left,
                    path,
                    visits,
                    max_visits,
                    max_candidates,
                    start,
                    is_target,
                    seen,
                    candidates,
                );
                path.pop();
            } else if slack_left > 0 && nd_u == rem_dist {
                path.push(ti);
                self.walk_macro(
                    next,
                    nd_u,
                    slack_left - 1,
                    path,
                    visits,
                    max_visits,
                    max_candidates,
                    start,
                    is_target,
                    seen,
                    candidates,
                );
                path.pop();
            }
            if candidates.len() >= max_candidates || *visits >= max_visits {
                return;
            }
        }
    }
}

fn has_full_rud(moves: &[Move]) -> bool {
    let mut has_u = false;
    let mut has_d = false;
    let mut has_r = false;
    for m in moves {
        match m.face_index() {
            0 => has_u = true,
            1 => has_d = true,
            2 => has_r = true,
            _ => {}
        }
    }
    has_u && has_d && has_r
}

pub fn solve_spec(
    spec: &IntermediateStateSpec,
    hard_alg_budget: usize,
    cfg: &SolveConfig,
    max_cases_per_step: Option<usize>,
) -> Result<SolveSpecOutput, String> {
    let enum_res = enumerate_spec(spec, hard_alg_budget)?;
    if enum_res.pruned {
        return Ok(SolveSpecOutput {
            pruned: true,
            step1_case_count: enum_res.step1_case_count,
            step2_case_count: enum_res.step2_case_count,
            step1_skip_rate: enum_res.step1_skip_rate,
            step2_skip_rate: enum_res.step2_skip_rate,
            step1_solved: Vec::new(),
            step2_solved: Vec::new(),
        });
    }

    let compiled: CompiledSpec = spec.compile()?;
    let step1_moves = parse_search_generators(&spec.step1_gens)?;
    let step2_moves = parse_search_generators(&spec.step2_gens)?;
    let step1_outer: Vec<Move> = step1_moves
        .iter()
        .filter_map(|m| match *m {
            SearchMove::Outer(om) => Some(om),
            _ => None,
        })
        .collect();
    let step2_outer: Vec<Move> = step2_moves
        .iter()
        .filter_map(|m| match *m {
            SearchMove::Outer(om) => Some(om),
            _ => None,
        })
        .collect();
    let step1_has_r = step1_moves.iter().any(|m| m.face_index() == 6);
    let step2_has_r = step2_moves.iter().any(|m| m.face_index() == 6);
    let limit1 = max_cases_per_step
        .unwrap_or(enum_res.step1_cases.len())
        .min(enum_res.step1_cases.len());
    let limit2 = max_cases_per_step
        .unwrap_or(enum_res.step2_cases.len())
        .min(enum_res.step2_cases.len());

    let mut step1_solved = Vec::with_capacity(limit1);
    if limit1 > 0 {
        let mut s1_targets = Vec::new();
        for (idx, &in_mid) in enum_res.s_mid_mask.iter().enumerate() {
            if in_mid {
                s1_targets.push(Cube5c5e::unrank_eo(idx as u32));
            }
        }
        let is_s1_target = |s: &Cube5c5e| s.is_eo_f2l_minus_1() && compiled.matches(s);
        let cases1 = &enum_res.step1_cases[..limit1];
        let mut solved_algs = solve_step_3x3_search(cases1, &s1_targets, &step1_moves, cfg);

        let mut unsolved_idx: Vec<usize> = Vec::new();
        for (i, algs) in solved_algs.iter().enumerate() {
            if algs.is_empty() && cfg.top_k > 0 {
                unsolved_idx.push(i);
            }
        }

        if !unsolved_idx.is_empty()
            && step1_has_r
            && has_full_rud(&step1_outer)
            && step1_moves.len() > 12
        {
            let rudr_moves =
                parse_search_generators(&["R".into(), "U".into(), "D".into(), "r".into()])?;
            let rudr_cases: Vec<crate::enumerator::CanonicalCase> =
                unsolved_idx.iter().map(|&i| cases1[i].clone()).collect();
            let rudr_algs = solve_step_3x3_search(&rudr_cases, &s1_targets, &rudr_moves, cfg);
            for (k, &i) in unsolved_idx.iter().enumerate() {
                if !rudr_algs[k].is_empty() {
                    solved_algs[i] = rudr_algs[k].clone();
                }
            }
            unsolved_idx.retain(|&i| solved_algs[i].is_empty());
        }

        if !unsolved_idx.is_empty()
            && has_full_rud(&step1_outer)
            && step1_outer.iter().any(|m| m.face_index() == 4)
            && step1_moves.len() > 12
        {
            let rudf_moves =
                parse_generators(&["R".into(), "U".into(), "D".into(), "F".into()])?;
            let rudf_cases: Vec<crate::enumerator::CanonicalCase> =
                unsolved_idx.iter().map(|&i| cases1[i].clone()).collect();
            let rudf_algs = solve_step_3x3(&rudf_cases, &s1_targets, &rudf_moves, cfg);
            for (k, &i) in unsolved_idx.iter().enumerate() {
                if !rudf_algs[k].is_empty() {
                    solved_algs[i] = rudf_algs[k].clone();
                }
            }
            unsolved_idx.retain(|&i| solved_algs[i].is_empty());
        }

        if !unsolved_idx.is_empty() && has_full_rud(&step1_outer) && step1_moves.len() > 9 {
            let rud_moves = parse_generators(&["R".into(), "U".into(), "D".into()])?;
            let rud_cases: Vec<crate::enumerator::CanonicalCase> =
                unsolved_idx.iter().map(|&i| cases1[i].clone()).collect();
            let rud_algs = solve_step_3x3(&rud_cases, &s1_targets, &rud_moves, cfg);
            for (k, &i) in unsolved_idx.iter().enumerate() {
                if !rud_algs[k].is_empty() {
                    solved_algs[i] = rud_algs[k].clone();
                }
            }
            unsolved_idx.retain(|&i| solved_algs[i].is_empty());
        }

        if !unsolved_idx.is_empty() && !step1_outer.is_empty() {
            let unsolved_states: Vec<Cube5c5e> = unsolved_idx
                .iter()
                .map(|&i| cases1[i].state)
                .collect();
            let macro_bfs = MacroBfsTable::build(&s1_targets, &step1_outer, &unsolved_states);
            for &i in &unsolved_idx {
                let state = cases1[i].state;
                let fallback = macro_bfs.extract_macro_algs(state, cfg, &is_s1_target);
                solved_algs[i] = fallback
                    .into_iter()
                    .filter(|alg| {
                        Cube3x3::from_5c5e(state)
                            .apply_alg(alg)
                            .ok()
                            .and_then(|c| c.to_5c5e())
                            .map(|c5| is_s1_target(&c5))
                            .unwrap_or(false)
                    })
                    .collect();
            }
        }

        for (case, algs) in cases1.iter().zip(solved_algs.into_iter()) {
            step1_solved.push(SolvedCase {
                cp: case.state.active_cp(),
                co: case.state.active_co(),
                ep: case.state.active_ep(),
                eo: case.state.active_eo(),
                multiplicity: case.multiplicity,
                algs,
            });
        }
    }

    let mut step2_solved = Vec::with_capacity(limit2);
    if limit2 > 0 {
        let solved = Cube5c5e::solved();
        let mut s2_targets: Vec<Cube5c5e> = Vec::new();
        if spec.allowed_post_adjust.is_empty() {
            s2_targets.push(solved);
        } else {
            for post in &spec.allowed_post_adjust {
                let t = solved.apply_alg(post)?;
                if !s2_targets.contains(&t) {
                    s2_targets.push(t);
                }
            }
        }
        let target_set: HashSet<Cube5c5e> = s2_targets.iter().copied().collect();
        let is_s2_target = |s: &Cube5c5e| target_set.contains(s);
        let cases2 = &enum_res.step2_cases[..limit2];
        let mut solved_algs = solve_step_3x3_search(cases2, &s2_targets, &step2_moves, cfg);

        let mut unsolved_idx: Vec<usize> = Vec::new();
        for (i, algs) in solved_algs.iter().enumerate() {
            if algs.is_empty() && cfg.top_k > 0 {
                unsolved_idx.push(i);
            }
        }

        if !unsolved_idx.is_empty()
            && step2_has_r
            && has_full_rud(&step2_outer)
            && step2_moves.len() > 12
        {
            let rudr_moves =
                parse_search_generators(&["R".into(), "U".into(), "D".into(), "r".into()])?;
            let rudr_cases: Vec<crate::enumerator::CanonicalCase> =
                unsolved_idx.iter().map(|&i| cases2[i].clone()).collect();
            let rudr_algs = solve_step_3x3_search(&rudr_cases, &s2_targets, &rudr_moves, cfg);
            for (k, &i) in unsolved_idx.iter().enumerate() {
                if !rudr_algs[k].is_empty() {
                    solved_algs[i] = rudr_algs[k].clone();
                }
            }
            unsolved_idx.retain(|&i| solved_algs[i].is_empty());
        }

        if !unsolved_idx.is_empty()
            && has_full_rud(&step2_outer)
            && step2_outer.iter().any(|m| m.face_index() == 4)
            && step2_moves.len() > 12
        {
            let rudf_moves =
                parse_generators(&["R".into(), "U".into(), "D".into(), "F".into()])?;
            let rudf_cases: Vec<crate::enumerator::CanonicalCase> =
                unsolved_idx.iter().map(|&i| cases2[i].clone()).collect();
            let rudf_algs = solve_step_3x3(&rudf_cases, &s2_targets, &rudf_moves, cfg);
            for (k, &i) in unsolved_idx.iter().enumerate() {
                if !rudf_algs[k].is_empty() {
                    solved_algs[i] = rudf_algs[k].clone();
                }
            }
            unsolved_idx.retain(|&i| solved_algs[i].is_empty());
        }

        if !unsolved_idx.is_empty() && has_full_rud(&step2_outer) && step2_moves.len() > 9 {
            let rud_moves = parse_generators(&["R".into(), "U".into(), "D".into()])?;
            let rud_cases: Vec<crate::enumerator::CanonicalCase> =
                unsolved_idx.iter().map(|&i| cases2[i].clone()).collect();
            let rud_algs = solve_step_3x3(&rud_cases, &s2_targets, &rud_moves, cfg);
            for (k, &i) in unsolved_idx.iter().enumerate() {
                if !rud_algs[k].is_empty() {
                    solved_algs[i] = rud_algs[k].clone();
                }
            }
            unsolved_idx.retain(|&i| solved_algs[i].is_empty());
        }

        if !unsolved_idx.is_empty() && !step2_outer.is_empty() {
            let unsolved_states: Vec<Cube5c5e> = unsolved_idx
                .iter()
                .map(|&i| cases2[i].state)
                .collect();
            let macro_bfs = MacroBfsTable::build(&s2_targets, &step2_outer, &unsolved_states);
            for &i in &unsolved_idx {
                let state = cases2[i].state;
                let fallback = macro_bfs.extract_macro_algs(state, cfg, &is_s2_target);
                solved_algs[i] = fallback
                    .into_iter()
                    .filter(|alg| {
                        Cube3x3::from_5c5e(state)
                            .apply_alg(alg)
                            .ok()
                            .and_then(|c| c.to_5c5e())
                            .map(|c5| is_s2_target(&c5))
                            .unwrap_or(false)
                    })
                    .collect();
            }
        }

        for (case, algs) in cases2.iter().zip(solved_algs.into_iter()) {
            step2_solved.push(SolvedCase {
                cp: case.state.active_cp(),
                co: case.state.active_co(),
                ep: case.state.active_ep(),
                eo: case.state.active_eo(),
                multiplicity: case.multiplicity,
                algs,
            });
        }
    }

    Ok(SolveSpecOutput {
        pruned: false,
        step1_case_count: enum_res.step1_case_count,
        step2_case_count: enum_res.step2_case_count,
        step1_skip_rate: enum_res.step1_skip_rate,
        step2_skip_rate: enum_res.step2_skip_rate,
        step1_solved,
        step2_solved,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::cube::{ACTIVE_CORNERS, ACTIVE_EDGES};
    use crate::spec::PieceSpec;
    use std::collections::BTreeMap;

    fn make_zz_ct_spec(name: &str, twisted: bool, gens: &[&str]) -> IntermediateStateSpec {
        let mut pieces = BTreeMap::new();
        for &c in &ACTIVE_CORNERS {
            let offset = if twisted {
                if c == "DFR" { 2 } else { 1 }
            } else {
                0
            };
            pieces.insert(
                c.to_string(),
                PieceSpec {
                    piece: c.to_string(),
                    perm: "any".to_string(),
                    orient_offset: Some(offset),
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
        let g: Vec<String> = gens.iter().map(|s| s.to_string()).collect();
        IntermediateStateSpec {
            name: name.to_string(),
            pieces,
            piece_separation: vec![],
            step1_gens: g.clone(),
            step2_gens: g,
            allowed_pre_adjust: vec!["".into(), "U".into(), "U'".into(), "U2".into()],
            allowed_post_adjust: vec!["".into(), "U".into(), "U'".into(), "U2".into()],
            corner_co_multiset: None,
            dfr_virtual_twist: 0,
            u_cp_solved: false,
        }
    }

    fn parse_seq(s: &str) -> Vec<Move> {
        s.split_ascii_whitespace()
            .map(|t| Move::from_str(t).unwrap())
            .collect()
    }

    fn format_seq(seq: &[Move]) -> String {
        seq.iter()
            .map(Move::as_str)
            .collect::<Vec<_>>()
            .join(" ")
    }

    #[test]
    fn simplify_moves_cancels_same_and_opposite_faces() {
        assert_eq!(format_seq(&simplify_moves(&parse_seq("R R'"))), "");
        assert_eq!(format_seq(&simplify_moves(&parse_seq("R R"))), "R2");
        assert_eq!(format_seq(&simplify_moves(&parse_seq("U D U'"))), "D");
        assert_eq!(
            format_seq(&simplify_moves(&parse_seq("R U R' R' F R F'"))),
            "R U R2 F R F'"
        );
    }

    #[test]
    fn solve_ru_sune_inverse() {
        let solved = Cube5c5e::solved();
        let state = solved.apply_alg("R U2 R' U' R U' R'").unwrap();
        let moves = parse_generators(&["R".into(), "U".into()]).unwrap();
        let solver = StepSolver::build(&[solved], moves);
        let cfg = SolveConfig {
            top_k: 3,
            slack: 1,
            max_depth: 10,
            max_nodes: 500_000,
        };
        let algs = solver.solve_case(state, &cfg, &|s| *s == solved);
        assert!(!algs.is_empty(), "expected at least one <R,U> solution");
        assert!(algs[0].split_ascii_whitespace().count() <= 7);
        for alg in &algs {
            assert_eq!(state.apply_alg(alg).unwrap(), solved, "alg failed: {}", alg);
        }
    }

    #[test]
    fn solve_rud_ttll_commutator_and_tsle_step1() {
        let solved = Cube5c5e::solved();
        let moves = parse_generators(&["R".into(), "U".into(), "D".into()]).unwrap();
        let solver = StepSolver::build(&[solved], moves.clone());
        let state = solved.apply_alg("R' D' R U R' D R U'").unwrap();
        let cfg = SolveConfig {
            top_k: 3,
            slack: 1,
            max_depth: 12,
            max_nodes: 1_000_000,
        };
        let algs = solver.solve_case(state, &cfg, &|s| *s == solved);
        assert!(!algs.is_empty(), "expected <R,U,D> solution");
        for alg in &algs {
            assert_eq!(state.apply_alg(alg).unwrap(), solved, "alg failed: {}", alg);
        }

        let spec = make_zz_ct_spec("ttll", false, &["R", "U", "D"]);
        let compiled = spec.compile().unwrap();
        let s1_case = solved.apply_alg("R U R'").unwrap();
        assert!(!compiled.matches(&s1_case));
        let targets: Vec<Cube5c5e> = (0..583_200u32)
            .map(Cube5c5e::unrank_eo)
            .filter(|s| compiled.matches(s))
            .collect();
        let s1_solver = StepSolver::build(&targets, moves);
        let s1_algs = s1_solver.solve_case(s1_case, &cfg, &|s| {
            s.is_eo_f2l_minus_1() && compiled.matches(s)
        });
        assert!(!s1_algs.is_empty());
        for alg in &s1_algs {
            let end = s1_case.apply_alg(alg).unwrap();
            assert!(end.is_eo_f2l_minus_1() && compiled.matches(&end));
        }
    }

    #[test]
    fn solve_ruf_non_eo_case() {
        let solved = Cube5c5e::solved();
        let state = solved.apply_alg("F R U R' U' F'").unwrap();
        let moves = parse_generators(&["R".into(), "U".into(), "F".into()]).unwrap();
        assert!(!is_eo_preserving_gens(&moves));
        let solver = StepSolver::build(&[solved], moves);
        let cfg = SolveConfig {
            top_k: 3,
            slack: 1,
            max_depth: 10,
            max_nodes: 500_000,
        };
        let algs = solver.solve_case(state, &cfg, &|s| *s == solved);
        assert!(!algs.is_empty(), "expected <R,U,F> solution");
        assert!(algs[0].split_ascii_whitespace().count() <= 6);
        for alg in &algs {
            assert_eq!(state.apply_alg(alg).unwrap(), solved, "alg failed: {}", alg);
        }
    }

    #[test]
    fn solve_rudf_vanilla_and_twisted_zz_ct_100_percent() {
        let cfg = SolveConfig::default();
        // Run the full uncapped <R,U,D,F> (9.3M-state BFS) suite in release mode;
        // run the lighter <R,U,D> (583k-state EO BFS) sample in unoptimized debug builds
        // so `scripts/check.sh` stays fast.
        let (gens, cap): (&[&str], Option<usize>) = if cfg!(debug_assertions) {
            (&["R", "U", "D"], Some(20))
        } else {
            (&["R", "U", "D", "F"], None)
        };
        let allowed_faces = ['R', 'U', 'D', 'F'];
        let post_targets: HashSet<Cube5c5e> = ["", "U", "U'", "U2"]
            .iter()
            .map(|a| Cube5c5e::solved().apply_alg(a).unwrap())
            .collect();

        for (name, twisted) in [("vanilla", false), ("twisted", true)] {
            let spec = make_zz_ct_spec(name, twisted, gens);
            let compiled = spec.compile().unwrap();
            let out = solve_spec(&spec, 220, &cfg, cap).unwrap();
            assert!(!out.pruned);
            assert!(!out.step1_solved.is_empty());
            assert!(!out.step2_solved.is_empty());

            for c in &out.step1_solved {
                assert!(!c.algs.is_empty(), "{} step1 unsolved case: {:?}", name, c);
                let start = Cube5c5e::from_active(c.cp, c.co, c.ep, c.eo);
                for alg in &c.algs {
                    for tok in alg.split_ascii_whitespace() {
                        let ch = tok.chars().next().unwrap();
                        assert!(
                            allowed_faces.contains(&ch),
                            "{} step1 disallowed move {} in {}",
                            name,
                            tok,
                            alg
                        );
                    }
                    let end = start.apply_alg(alg).unwrap();
                    assert!(
                        end.is_eo_f2l_minus_1() && compiled.matches(&end),
                        "{} step1 bad alg: {}",
                        name,
                        alg
                    );
                }
            }
            for c in &out.step2_solved {
                assert!(!c.algs.is_empty(), "{} step2 unsolved case: {:?}", name, c);
                let start = Cube5c5e::from_active(c.cp, c.co, c.ep, c.eo);
                for alg in &c.algs {
                    for tok in alg.split_ascii_whitespace() {
                        let ch = tok.chars().next().unwrap();
                        assert!(
                            allowed_faces.contains(&ch),
                            "{} step2 disallowed move {} in {}",
                            name,
                            tok,
                            alg
                        );
                    }
                    let end = start.apply_alg(alg).unwrap();
                    assert!(
                        post_targets.contains(&end),
                        "{} step2 bad alg: {}",
                        name,
                        alg
                    );
                }
            }
        }
    }

    #[test]
    fn solve_cp_first_2gll_100_percent() {
        let mut spec = make_zz_ct_spec("cp_first_2gll", false, &["R", "U", "D", "F"]);
        spec.u_cp_solved = true;
        spec.step2_gens = vec!["R".into(), "U".into()];
        spec.pieces.get_mut("DFR").unwrap().perm = "solved".to_string();
        spec.pieces.get_mut("DFR").unwrap().orient_offset = Some(0);
        spec.pieces.get_mut("FR").unwrap().perm = "solved".to_string();
        for c in ["UFR", "UFL", "UBL", "UBR"] {
            spec.pieces.get_mut(c).unwrap().orient_offset = None;
        }
        let compiled = spec.compile().unwrap();
        let cfg = SolveConfig::default();
        let cap: Option<usize> = if cfg!(debug_assertions) {
            Some(12)
        } else {
            None
        };
        let out = solve_spec(&spec, 220, &cfg, cap).unwrap();
        assert!(!out.pruned);
        assert_eq!(out.step1_case_count, 116);
        assert_eq!(out.step2_case_count, 84);
        let post_targets: HashSet<Cube5c5e> = ["", "U", "U'", "U2"]
            .iter()
            .map(|a| Cube5c5e::solved().apply_alg(a).unwrap())
            .collect();
        for c in &out.step1_solved {
            assert!(!c.algs.is_empty(), "cp_first_2gll step1 unsolved: {:?}", c);
            let start = Cube5c5e::from_active(c.cp, c.co, c.ep, c.eo);
            for alg in &c.algs {
                for tok in alg.split_ascii_whitespace() {
                    let ch = tok.chars().next().unwrap();
                    assert!(
                        matches!(ch, 'R' | 'U' | 'D' | 'F'),
                        "bad step1 move {} in {}",
                        tok,
                        alg
                    );
                }
                let end = start.apply_alg(alg).unwrap();
                assert!(
                    end.is_eo_f2l_minus_1() && compiled.matches(&end),
                    "bad step1 alg: {}",
                    alg
                );
            }
        }
        for c in &out.step2_solved {
            assert!(!c.algs.is_empty(), "cp_first_2gll step2 unsolved: {:?}", c);
            let start = Cube5c5e::from_active(c.cp, c.co, c.ep, c.eo);
            for alg in &c.algs {
                for tok in alg.split_ascii_whitespace() {
                    let ch = tok.chars().next().unwrap();
                    assert!(
                        matches!(ch, 'R' | 'U'),
                        "bad step2 non-2gen move {} in {}",
                        tok,
                        alg
                    );
                }
                let end = start.apply_alg(alg).unwrap();
                assert!(post_targets.contains(&end), "bad step2 alg: {}", alg);
            }
        }
    }
}
