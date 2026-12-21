use std::collections::HashSet;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::thread;

use crate::cube::{Cube5c5e, Move, SearchMove};
use crate::cube3x3::{
    corner_move_delta, corner_move_dst, edge_move_delta, edge_move_dst, Cube3x3,
};
use crate::enumerator::CanonicalCase;
use crate::solver::SolveConfig;

// Exact 5 admissible pruning table sizes:
//   f2l_corners_dist: 8*7*6 * 27         =   9,072 bytes
//   d_edges_dist:     12*11*10*9 * 16    = 190,080 bytes
//   e_edges_dist:     12*11*10 * 8       =  10,560 bytes
//   u_corners_dist:   8*7*6*5 * 81       = 136,080 bytes
//   u_edges_dist:     12*11*10*9 * 16    = 190,080 bytes
// Total:                                 535,872 bytes (~523 KB < 600 KB).
const F2L_CORNERS_POS_COUNT: usize = 8 * 7 * 6; // 336
const F2L_CORNERS_SIZE: usize = F2L_CORNERS_POS_COUNT * 27; // 9,072

const E_EDGES_POS_COUNT: usize = 12 * 11 * 10; // 1,320
const E_EDGES_SIZE: usize = E_EDGES_POS_COUNT * 8; // 10,560

const U_CORNERS_POS_COUNT: usize = 8 * 7 * 6 * 5; // 1,680
const U_CORNERS_SIZE: usize = U_CORNERS_POS_COUNT * 81; // 136,080

const U_EDGES_POS_COUNT: usize = 12 * 11 * 10 * 9; // 11,880
const U_EDGES_SIZE: usize = U_EDGES_POS_COUNT * 16; // 190,080

const BWD_MAX_DEPTH_SMALL: usize = 7;
const BWD_MAX_DEPTH_LARGE: usize = 4;
const BWD_MAX_STATES_SMALL: usize = if cfg!(debug_assertions) {
    600_000
} else {
    16_000_000
};
const BWD_MAX_STATES_LARGE: usize = 500_000;

const UNVISITED: u8 = u8::MAX;

#[derive(Clone, Copy, Debug)]
struct PieceState {
    c_pos: [u8; 8],
    c_ori: [u8; 8],
    e_pos: [u8; 12],
    e_ori: [u8; 12],
}

impl PieceState {
    #[inline]
    fn from_cube3x3(c: &Cube3x3) -> Self {
        let mut c_pos = [0u8; 8];
        let mut c_ori = [0u8; 8];
        for slot in 0..8 {
            let p = c.cp[slot] as usize;
            c_pos[p] = slot as u8;
            c_ori[p] = c.co[slot];
        }
        let mut e_pos = [0u8; 12];
        let mut e_ori = [0u8; 12];
        for slot in 0..12 {
            let p = c.ep[slot] as usize;
            e_pos[p] = slot as u8;
            e_ori[p] = c.eo[slot];
        }
        PieceState {
            c_pos,
            c_ori,
            e_pos,
            e_ori,
        }
    }

    #[inline]
    fn to_cube3x3(self) -> Cube3x3 {
        let mut cp = [0u8; 8];
        let mut co = [0u8; 8];
        for p in 0..8 {
            let s = self.c_pos[p] as usize;
            cp[s] = p as u8;
            co[s] = self.c_ori[p];
        }
        let mut ep = [0u8; 12];
        let mut eo = [0u8; 12];
        for p in 0..12 {
            let s = self.e_pos[p] as usize;
            ep[s] = p as u8;
            eo[s] = self.e_ori[p];
        }
        Cube3x3 { cp, co, ep, eo }
    }

    #[inline]
    fn apply_move(
        self,
        mi: usize,
        c_dst: &[[u8; 8]; 18],
        c_delta: &[[u8; 8]; 18],
        e_dst: &[[u8; 12]; 18],
        e_delta: &[[u8; 12]; 18],
    ) -> Self {
        let cd = &c_dst[mi];
        let co = &c_delta[mi];
        let ed = &e_dst[mi];
        let eo = &e_delta[mi];

        let mut nc_pos = [0u8; 8];
        let mut nc_ori = [0u8; 8];
        for p in 0..8 {
            let s = self.c_pos[p] as usize;
            nc_pos[p] = cd[s];
            let mut no = self.c_ori[p] + co[s];
            if no >= 3 {
                no -= 3;
            }
            nc_ori[p] = no;
        }

        let mut ne_pos = [0u8; 12];
        let mut ne_ori = [0u8; 12];
        for p in 0..12 {
            let s = self.e_pos[p] as usize;
            ne_pos[p] = ed[s];
            ne_ori[p] = self.e_ori[p] ^ eo[s];
        }

        PieceState {
            c_pos: nc_pos,
            c_ori: nc_ori,
            e_pos: ne_pos,
            e_ori: ne_ori,
        }
    }
}

#[inline]
fn rank_perm3_8(p0: u8, p1: u8, p2: u8) -> usize {
    let a = p0 as usize;
    let b0 = p1 as usize;
    let b = b0 - (b0 > a) as usize;
    let c0 = p2 as usize;
    let c = c0 - (c0 > a) as usize - (c0 > b0) as usize;
    (a * 7 + b) * 6 + c
}

#[inline]
fn rank_perm4_8(p0: u8, p1: u8, p2: u8, p3: u8) -> usize {
    let a = p0 as usize;
    let b0 = p1 as usize;
    let b = b0 - (b0 > a) as usize;
    let c0 = p2 as usize;
    let c = c0 - (c0 > a) as usize - (c0 > b0) as usize;
    let d0 = p3 as usize;
    let d = d0 - (d0 > a) as usize - (d0 > b0) as usize - (d0 > c0) as usize;
    ((a * 7 + b) * 6 + c) * 5 + d
}

#[inline]
fn rank_perm3_12(p0: u8, p1: u8, p2: u8) -> usize {
    let a = p0 as usize;
    let b0 = p1 as usize;
    let b = b0 - (b0 > a) as usize;
    let c0 = p2 as usize;
    let c = c0 - (c0 > a) as usize - (c0 > b0) as usize;
    (a * 11 + b) * 10 + c
}

#[inline]
fn rank_perm4_12(p0: u8, p1: u8, p2: u8, p3: u8) -> usize {
    let a = p0 as usize;
    let b0 = p1 as usize;
    let b = b0 - (b0 > a) as usize;
    let c0 = p2 as usize;
    let c = c0 - (c0 > a) as usize - (c0 > b0) as usize;
    let d0 = p3 as usize;
    let d = d0 - (d0 > a) as usize - (d0 > b0) as usize - (d0 > c0) as usize;
    ((a * 11 + b) * 10 + c) * 9 + d
}

#[inline]
fn idx_f2l_corners(s: &PieceState) -> usize {
    let pr = rank_perm3_8(s.c_pos[5], s.c_pos[6], s.c_pos[7]);
    let or = (s.c_ori[5] as usize) * 9 + (s.c_ori[6] as usize) * 3 + (s.c_ori[7] as usize);
    pr * 27 + or
}

#[inline]
fn idx_d_edges(s: &PieceState) -> usize {
    let pr = rank_perm4_12(s.e_pos[8], s.e_pos[9], s.e_pos[10], s.e_pos[11]);
    let or = ((s.e_ori[8] as usize) << 3)
        | ((s.e_ori[9] as usize) << 2)
        | ((s.e_ori[10] as usize) << 1)
        | (s.e_ori[11] as usize);
    pr * 16 + or
}

#[inline]
fn idx_e_edges(s: &PieceState) -> usize {
    let pr = rank_perm3_12(s.e_pos[5], s.e_pos[6], s.e_pos[7]);
    let or = ((s.e_ori[5] as usize) << 2)
        | ((s.e_ori[6] as usize) << 1)
        | (s.e_ori[7] as usize);
    pr * 8 + or
}

#[inline]
fn idx_u_corners(s: &PieceState) -> usize {
    let pr = rank_perm4_8(s.c_pos[0], s.c_pos[1], s.c_pos[2], s.c_pos[3]);
    let or = (s.c_ori[0] as usize) * 27
        + (s.c_ori[1] as usize) * 9
        + (s.c_ori[2] as usize) * 3
        + (s.c_ori[3] as usize);
    pr * 81 + or
}

#[inline]
fn idx_u_edges(s: &PieceState) -> usize {
    let pr = rank_perm4_12(s.e_pos[0], s.e_pos[1], s.e_pos[2], s.e_pos[3]);
    let or = ((s.e_ori[0] as usize) << 3)
        | ((s.e_ori[1] as usize) << 2)
        | ((s.e_ori[2] as usize) << 1)
        | (s.e_ori[3] as usize);
    pr * 16 + or
}

#[inline]
fn pack_3(pos: [u8; 3], ori: [u8; 3]) -> u32 {
    (pos[0] as u32)
        | ((pos[1] as u32) << 4)
        | ((pos[2] as u32) << 8)
        | ((ori[0] as u32) << 16)
        | ((ori[1] as u32) << 18)
        | ((ori[2] as u32) << 20)
}

#[inline]
fn unpack_3(v: u32) -> ([u8; 3], [u8; 3]) {
    (
        [
            (v & 0xf) as u8,
            ((v >> 4) & 0xf) as u8,
            ((v >> 8) & 0xf) as u8,
        ],
        [
            ((v >> 16) & 0x3) as u8,
            ((v >> 18) & 0x3) as u8,
            ((v >> 20) & 0x3) as u8,
        ],
    )
}

#[inline]
fn pack_4(pos: [u8; 4], ori: [u8; 4]) -> u32 {
    (pos[0] as u32)
        | ((pos[1] as u32) << 4)
        | ((pos[2] as u32) << 8)
        | ((pos[3] as u32) << 12)
        | ((ori[0] as u32) << 16)
        | ((ori[1] as u32) << 18)
        | ((ori[2] as u32) << 20)
        | ((ori[3] as u32) << 22)
}

#[inline]
fn unpack_4(v: u32) -> ([u8; 4], [u8; 4]) {
    (
        [
            (v & 0xf) as u8,
            ((v >> 4) & 0xf) as u8,
            ((v >> 8) & 0xf) as u8,
            ((v >> 12) & 0xf) as u8,
        ],
        [
            ((v >> 16) & 0x3) as u8,
            ((v >> 18) & 0x3) as u8,
            ((v >> 20) & 0x3) as u8,
            ((v >> 22) & 0x3) as u8,
        ],
    )
}

fn build_c3_table(seeds: &[([u8; 3], [u8; 3])], inv_move_indices: &[usize]) -> Vec<u8> {
    let c_dst = corner_move_dst();
    let c_delta = corner_move_delta();
    let mut dist = vec![UNVISITED; F2L_CORNERS_SIZE];
    let mut queue = Vec::with_capacity(F2L_CORNERS_SIZE);
    for &(pos, ori) in seeds {
        let idx = rank_perm3_8(pos[0], pos[1], pos[2]) * 27
            + (ori[0] as usize) * 9
            + (ori[1] as usize) * 3
            + (ori[2] as usize);
        if dist[idx] == UNVISITED {
            dist[idx] = 0;
            queue.push(pack_3(pos, ori));
        }
    }
    let mut head = 0usize;
    while head < queue.len() {
        let (pos, ori) = unpack_3(queue[head]);
        let cur_idx = rank_perm3_8(pos[0], pos[1], pos[2]) * 27
            + (ori[0] as usize) * 9
            + (ori[1] as usize) * 3
            + (ori[2] as usize);
        let nd = dist[cur_idx] + 1;
        head += 1;
        for &mi in inv_move_indices {
            let cd = &c_dst[mi];
            let co = &c_delta[mi];
            let s0 = pos[0] as usize;
            let s1 = pos[1] as usize;
            let s2 = pos[2] as usize;
            let np = [cd[s0], cd[s1], cd[s2]];
            let no = [
                (ori[0] + co[s0]) % 3,
                (ori[1] + co[s1]) % 3,
                (ori[2] + co[s2]) % 3,
            ];
            let nidx = rank_perm3_8(np[0], np[1], np[2]) * 27
                + (no[0] as usize) * 9
                + (no[1] as usize) * 3
                + (no[2] as usize);
            if dist[nidx] == UNVISITED {
                dist[nidx] = nd;
                queue.push(pack_3(np, no));
            }
        }
    }
    dist
}

fn build_c4_table(seeds: &[([u8; 4], [u8; 4])], inv_move_indices: &[usize]) -> Vec<u8> {
    let c_dst = corner_move_dst();
    let c_delta = corner_move_delta();
    let mut dist = vec![UNVISITED; U_CORNERS_SIZE];
    let mut queue = Vec::with_capacity(U_CORNERS_SIZE);
    for &(pos, ori) in seeds {
        let idx = rank_perm4_8(pos[0], pos[1], pos[2], pos[3]) * 81
            + (ori[0] as usize) * 27
            + (ori[1] as usize) * 9
            + (ori[2] as usize) * 3
            + (ori[3] as usize);
        if dist[idx] == UNVISITED {
            dist[idx] = 0;
            queue.push(pack_4(pos, ori));
        }
    }
    let mut head = 0usize;
    while head < queue.len() {
        let (pos, ori) = unpack_4(queue[head]);
        let cur_idx = rank_perm4_8(pos[0], pos[1], pos[2], pos[3]) * 81
            + (ori[0] as usize) * 27
            + (ori[1] as usize) * 9
            + (ori[2] as usize) * 3
            + (ori[3] as usize);
        let nd = dist[cur_idx] + 1;
        head += 1;
        for &mi in inv_move_indices {
            let cd = &c_dst[mi];
            let co = &c_delta[mi];
            let s0 = pos[0] as usize;
            let s1 = pos[1] as usize;
            let s2 = pos[2] as usize;
            let s3 = pos[3] as usize;
            let np = [cd[s0], cd[s1], cd[s2], cd[s3]];
            let no = [
                (ori[0] + co[s0]) % 3,
                (ori[1] + co[s1]) % 3,
                (ori[2] + co[s2]) % 3,
                (ori[3] + co[s3]) % 3,
            ];
            let nidx = rank_perm4_8(np[0], np[1], np[2], np[3]) * 81
                + (no[0] as usize) * 27
                + (no[1] as usize) * 9
                + (no[2] as usize) * 3
                + (no[3] as usize);
            if dist[nidx] == UNVISITED {
                dist[nidx] = nd;
                queue.push(pack_4(np, no));
            }
        }
    }
    dist
}

fn build_e3_table(seeds: &[([u8; 3], [u8; 3])], inv_move_indices: &[usize]) -> Vec<u8> {
    let e_dst = edge_move_dst();
    let e_delta = edge_move_delta();
    let mut dist = vec![UNVISITED; E_EDGES_SIZE];
    let mut queue = Vec::with_capacity(E_EDGES_SIZE);
    for &(pos, ori) in seeds {
        let idx = rank_perm3_12(pos[0], pos[1], pos[2]) * 8
            + ((ori[0] as usize) << 2)
            + ((ori[1] as usize) << 1)
            + (ori[2] as usize);
        if dist[idx] == UNVISITED {
            dist[idx] = 0;
            queue.push(pack_3(pos, ori));
        }
    }
    let mut head = 0usize;
    while head < queue.len() {
        let (pos, ori) = unpack_3(queue[head]);
        let cur_idx = rank_perm3_12(pos[0], pos[1], pos[2]) * 8
            + ((ori[0] as usize) << 2)
            + ((ori[1] as usize) << 1)
            + (ori[2] as usize);
        let nd = dist[cur_idx] + 1;
        head += 1;
        for &mi in inv_move_indices {
            let ed = &e_dst[mi];
            let eo = &e_delta[mi];
            let s0 = pos[0] as usize;
            let s1 = pos[1] as usize;
            let s2 = pos[2] as usize;
            let np = [ed[s0], ed[s1], ed[s2]];
            let no = [ori[0] ^ eo[s0], ori[1] ^ eo[s1], ori[2] ^ eo[s2]];
            let nidx = rank_perm3_12(np[0], np[1], np[2]) * 8
                + ((no[0] as usize) << 2)
                + ((no[1] as usize) << 1)
                + (no[2] as usize);
            if dist[nidx] == UNVISITED {
                dist[nidx] = nd;
                queue.push(pack_3(np, no));
            }
        }
    }
    dist
}

fn build_e4_table(seeds: &[([u8; 4], [u8; 4])], inv_move_indices: &[usize]) -> Vec<u8> {
    let e_dst = edge_move_dst();
    let e_delta = edge_move_delta();
    let mut dist = vec![UNVISITED; U_EDGES_SIZE];
    let mut queue = Vec::with_capacity(U_EDGES_SIZE);
    for &(pos, ori) in seeds {
        let idx = rank_perm4_12(pos[0], pos[1], pos[2], pos[3]) * 16
            + ((ori[0] as usize) << 3)
            + ((ori[1] as usize) << 2)
            + ((ori[2] as usize) << 1)
            + (ori[3] as usize);
        if dist[idx] == UNVISITED {
            dist[idx] = 0;
            queue.push(pack_4(pos, ori));
        }
    }
    let mut head = 0usize;
    while head < queue.len() {
        let (pos, ori) = unpack_4(queue[head]);
        let cur_idx = rank_perm4_12(pos[0], pos[1], pos[2], pos[3]) * 16
            + ((ori[0] as usize) << 3)
            + ((ori[1] as usize) << 2)
            + ((ori[2] as usize) << 1)
            + (ori[3] as usize);
        let nd = dist[cur_idx] + 1;
        head += 1;
        for &mi in inv_move_indices {
            let ed = &e_dst[mi];
            let eo = &e_delta[mi];
            let s0 = pos[0] as usize;
            let s1 = pos[1] as usize;
            let s2 = pos[2] as usize;
            let s3 = pos[3] as usize;
            let np = [ed[s0], ed[s1], ed[s2], ed[s3]];
            let no = [
                ori[0] ^ eo[s0],
                ori[1] ^ eo[s1],
                ori[2] ^ eo[s2],
                ori[3] ^ eo[s3],
            ];
            let nidx = rank_perm4_12(np[0], np[1], np[2], np[3]) * 16
                + ((no[0] as usize) << 3)
                + ((no[1] as usize) << 2)
                + ((no[2] as usize) << 1)
                + (no[3] as usize);
            if dist[nidx] == UNVISITED {
                dist[nidx] = nd;
                queue.push(pack_4(np, no));
            }
        }
    }
    dist
}

#[inline]
fn hash_u128(k: u128) -> usize {
    let mut x = (k as u64) ^ ((k >> 64) as u64).rotate_left(29);
    x = (x ^ (x >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
    x = (x ^ (x >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
    (x ^ (x >> 31)) as usize
}

#[inline]
fn pack_with_rot(cube: &Cube3x3, x_rot: u8) -> u128 {
    cube.pack_u128() | (((x_rot & 3) as u128) << 100)
}

/// Compact open-addressed backward distance + first-forward-move table.
/// Entry byte layout: bits 5..8 = dist (0..=7), bits 0..5 = forward move index (0..21 or 31 for target).
struct BackwardTable3x3 {
    keys: Vec<u128>,
    vals: Vec<u8>,
    mask: usize,
    complete_depth: usize,
}

impl BackwardTable3x3 {
    fn build(targets: &[Cube3x3], moves: &[SearchMove]) -> Self {
        let is_small = targets.len() <= 32;
        let max_depth = if is_small {
            BWD_MAX_DEPTH_SMALL
        } else {
            BWD_MAX_DEPTH_LARGE
        };
        let max_states = if is_small {
            BWD_MAX_STATES_SMALL
        } else {
            BWD_MAX_STATES_LARGE
        };

        let mut cap = 1024usize;
        while cap < max_states * 2 {
            cap <<= 1;
        }
        let mut table = BackwardTable3x3 {
            keys: vec![u128::MAX; cap],
            vals: vec![0; cap],
            mask: cap - 1,
            complete_depth: 0,
        };

        let mut frontier: Vec<(Cube3x3, u8)> = Vec::with_capacity(targets.len().max(64));
        let mut len = 0usize;
        for &t in targets {
            let k = pack_with_rot(&t, 0);
            if table.insert_if_absent(k, 31) {
                frontier.push((t, 0));
                len += 1;
            }
        }

        for d in 1..=max_depth {
            let mut next_frontier: Vec<(Cube3x3, u8)> = Vec::new();
            let mut hit_cap = false;
            'layer: for &(st, x_rot) in &frontier {
                for &sm in moves {
                    let (inv_mv, prev_rot) = sm.backward_fixed(x_rot);
                    let prev = st.apply_move(inv_mv);
                    let pk = pack_with_rot(&prev, prev_rot);
                    let val = ((d as u8) << 5) | (sm.index() as u8);
                    if table.insert_if_absent(pk, val) {
                        if d < max_depth {
                            next_frontier.push((prev, prev_rot));
                        }
                        len += 1;
                        if len >= max_states {
                            hit_cap = true;
                            break 'layer;
                        }
                    }
                }
            }
            if hit_cap {
                break;
            }
            table.complete_depth = d;
            frontier = next_frontier;
            if frontier.is_empty() {
                break;
            }
        }

        table
    }

    #[inline]
    fn insert_if_absent(&mut self, key: u128, val: u8) -> bool {
        let mut idx = hash_u128(key) & self.mask;
        loop {
            let existing = self.keys[idx];
            if existing == key {
                return false;
            }
            if existing == u128::MAX {
                self.keys[idx] = key;
                self.vals[idx] = val;
                return true;
            }
            idx = (idx + 1) & self.mask;
        }
    }

    #[inline]
    fn get(&self, key: u128) -> Option<(u8, u8)> {
        let mut idx = hash_u128(key) & self.mask;
        loop {
            let existing = self.keys[idx];
            if existing == key {
                let v = self.vals[idx];
                return Some((v >> 5, v & 0x1f));
            }
            if existing == u128::MAX {
                return None;
            }
            idx = (idx + 1) & self.mask;
        }
    }

    fn reconstruct_suffix(&self, mut state: Cube3x3, mut x_rot: u8) -> Option<Vec<SearchMove>> {
        let mut suffix = Vec::with_capacity(self.complete_depth + 1);
        for _ in 0..=BWD_MAX_DEPTH_SMALL {
            let (d, mi) = self.get(pack_with_rot(&state, x_rot))?;
            if d == 0 {
                return if x_rot == 0 { Some(suffix) } else { None };
            }
            if mi >= 21 {
                return None;
            }
            let sm = SearchMove::ALL[mi as usize];
            suffix.push(sm);
            let (fixed_mv, next_rot) = sm.forward_fixed(x_rot);
            state = state.apply_move(fixed_mv);
            x_rot = next_rot;
        }
        None
    }
}

#[inline]
fn move_from_face_turns(face_idx: u8, turns: u8) -> Option<SearchMove> {
    if face_idx == 6 {
        return match turns & 3 {
            0 => None,
            1 => Some(SearchMove::RWide),
            2 => Some(SearchMove::RWide2),
            _ => Some(SearchMove::RWidePrime),
        };
    }
    let base = (face_idx as usize) * 3;
    match turns & 3 {
        0 => None,
        1 => Some(SearchMove::Outer(Move::ALL[base])),
        2 => Some(SearchMove::Outer(Move::ALL[base + 2])),
        _ => Some(SearchMove::Outer(Move::ALL[base + 1])),
    }
}

fn simplify_moves(raw: &[SearchMove]) -> Vec<SearchMove> {
    let mut stack: Vec<SearchMove> = Vec::with_capacity(raw.len());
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
            } else if fa < 6 && fb < 6 && (fa / 2) == (fb / 2) && fa > fb {
                stack.swap(idx - 2, idx - 1);
                idx -= 1;
            } else {
                break;
            }
        }
    }
    stack
}

fn format_moves(moves: &[SearchMove]) -> String {
    let mut out = String::new();
    for (i, mv) in moves.iter().enumerate() {
        if i > 0 {
            out.push(' ');
        }
        out.push_str(mv.as_str());
    }
    out
}

pub struct Solver3x3 {
    pub f2l_corners_dist: Vec<u8>,
    pub d_edges_dist: Vec<u8>,
    pub e_edges_dist: Vec<u8>,
    pub u_corners_dist: Vec<u8>,
    pub u_edges_dist: Vec<u8>,
    bwd: BackwardTable3x3,
    moves: Vec<SearchMove>,
    move_fixed_idx: Vec<[usize; 4]>,
    move_next_rot: Vec<[u8; 4]>,
    move_faces: Vec<u8>,
    target_set: HashSet<u128>,
    c_dst: &'static [[u8; 8]; 18],
    c_delta: &'static [[u8; 8]; 18],
    e_dst: &'static [[u8; 12]; 18],
    e_delta: &'static [[u8; 12]; 18],
}

impl Solver3x3 {
    pub fn build(targets_5c5e: &[Cube5c5e], moves: Vec<Move>) -> Self {
        let search_moves: Vec<SearchMove> = moves.into_iter().map(SearchMove::Outer).collect();
        Self::build_search(targets_5c5e, search_moves)
    }

    pub fn build_search(targets_5c5e: &[Cube5c5e], moves: Vec<SearchMove>) -> Self {
        let targets: Vec<Cube3x3> = targets_5c5e
            .iter()
            .copied()
            .map(Cube3x3::from_5c5e)
            .collect();
        Self::build_from_3x3_search(&targets, moves)
    }

    pub fn build_from_3x3(targets: &[Cube3x3], moves: Vec<Move>) -> Self {
        let search_moves: Vec<SearchMove> = moves.into_iter().map(SearchMove::Outer).collect();
        Self::build_from_3x3_search(targets, search_moves)
    }

    pub fn build_from_3x3_search(targets: &[Cube3x3], moves: Vec<SearchMove>) -> Self {
        let has_wide_r = moves.iter().any(|m| m.face_index() == 6);
        let mut seen_inv = [false; 18];
        for &sm in &moves {
            if has_wide_r {
                for rot in 0..4u8 {
                    let (fm, _) = sm.forward_fixed(rot);
                    seen_inv[fm.inverse().index()] = true;
                }
            } else {
                let (fm, _) = sm.forward_fixed(0);
                seen_inv[fm.inverse().index()] = true;
            }
        }
        let inv_move_indices: Vec<usize> = (0..18).filter(|&i| seen_inv[i]).collect();

        let mut move_fixed_idx: Vec<[usize; 4]> = Vec::with_capacity(moves.len());
        let mut move_next_rot: Vec<[u8; 4]> = Vec::with_capacity(moves.len());
        for &sm in &moves {
            let mut fidx = [0usize; 4];
            let mut nrot = [0u8; 4];
            for rot in 0..4u8 {
                let (fm, nr) = sm.forward_fixed(rot);
                fidx[rot as usize] = fm.index();
                nrot[rot as usize] = nr;
            }
            move_fixed_idx.push(fidx);
            move_next_rot.push(nrot);
        }
        let move_faces: Vec<u8> = moves.iter().map(|m| m.face_index()).collect();

        let mut f2l_c_seeds: Vec<([u8; 3], [u8; 3])> = Vec::with_capacity(targets.len().max(1));
        let mut d_e_seeds: Vec<([u8; 4], [u8; 4])> = Vec::with_capacity(targets.len().max(1));
        let mut e_e_seeds: Vec<([u8; 3], [u8; 3])> = Vec::with_capacity(targets.len().max(1));
        let mut u_c_seeds: Vec<([u8; 4], [u8; 4])> = Vec::with_capacity(targets.len().max(1));
        let mut u_e_seeds: Vec<([u8; 4], [u8; 4])> = Vec::with_capacity(targets.len().max(1));
        let mut target_set: HashSet<u128> = HashSet::with_capacity(targets.len().max(1));

        for t in targets {
            let ps = PieceState::from_cube3x3(t);
            f2l_c_seeds.push((
                [ps.c_pos[5], ps.c_pos[6], ps.c_pos[7]],
                [ps.c_ori[5], ps.c_ori[6], ps.c_ori[7]],
            ));
            d_e_seeds.push((
                [ps.e_pos[8], ps.e_pos[9], ps.e_pos[10], ps.e_pos[11]],
                [ps.e_ori[8], ps.e_ori[9], ps.e_ori[10], ps.e_ori[11]],
            ));
            e_e_seeds.push((
                [ps.e_pos[5], ps.e_pos[6], ps.e_pos[7]],
                [ps.e_ori[5], ps.e_ori[6], ps.e_ori[7]],
            ));
            u_c_seeds.push((
                [ps.c_pos[0], ps.c_pos[1], ps.c_pos[2], ps.c_pos[3]],
                [ps.c_ori[0], ps.c_ori[1], ps.c_ori[2], ps.c_ori[3]],
            ));
            u_e_seeds.push((
                [ps.e_pos[0], ps.e_pos[1], ps.e_pos[2], ps.e_pos[3]],
                [ps.e_ori[0], ps.e_ori[1], ps.e_ori[2], ps.e_ori[3]],
            ));
            target_set.insert(t.pack_u128());
        }

        let f2l_corners_dist = build_c3_table(&f2l_c_seeds, &inv_move_indices);
        let d_edges_dist = build_e4_table(&d_e_seeds, &inv_move_indices);
        let e_edges_dist = build_e3_table(&e_e_seeds, &inv_move_indices);
        let u_corners_dist = build_c4_table(&u_c_seeds, &inv_move_indices);
        let u_edges_dist = build_e4_table(&u_e_seeds, &inv_move_indices);
        let bwd = BackwardTable3x3::build(targets, &moves);

        Solver3x3 {
            f2l_corners_dist,
            d_edges_dist,
            e_edges_dist,
            u_corners_dist,
            u_edges_dist,
            bwd,
            moves,
            move_fixed_idx,
            move_next_rot,
            move_faces,
            target_set,
            c_dst: corner_move_dst(),
            c_delta: corner_move_delta(),
            e_dst: edge_move_dst(),
            e_delta: edge_move_delta(),
        }
    }

    pub fn pruning_table_bytes(&self) -> usize {
        self.f2l_corners_dist.len()
            + self.d_edges_dist.len()
            + self.e_edges_dist.len()
            + self.u_corners_dist.len()
            + self.u_edges_dist.len()
    }

    #[inline]
    fn heuristic(&self, s: &PieceState) -> u8 {
        let mut h = self.f2l_corners_dist[idx_f2l_corners(s)];
        let d2 = self.e_edges_dist[idx_e_edges(s)];
        if d2 > h {
            h = d2;
        }
        let d3 = self.d_edges_dist[idx_d_edges(s)];
        if d3 > h {
            h = d3;
        }
        let d4 = self.u_corners_dist[idx_u_corners(s)];
        if d4 > h {
            h = d4;
        }
        let d5 = self.u_edges_dist[idx_u_edges(s)];
        if d5 > h {
            h = d5;
        }
        h
    }

    #[inline]
    fn exceeds_bound(&self, s: &PieceState, rem: u8) -> bool {
        if self.f2l_corners_dist[idx_f2l_corners(s)] > rem {
            return true;
        }
        if self.e_edges_dist[idx_e_edges(s)] > rem {
            return true;
        }
        if self.d_edges_dist[idx_d_edges(s)] > rem {
            return true;
        }
        if self.u_corners_dist[idx_u_corners(s)] > rem {
            return true;
        }
        if self.u_edges_dist[idx_u_edges(s)] > rem {
            return true;
        }
        false
    }

    pub fn solve_case(&self, start_5c5e: Cube5c5e, cfg: &SolveConfig) -> Vec<String> {
        let start3 = Cube3x3::from_5c5e(start_5c5e);
        if self.target_set.contains(&start3.pack_u128()) {
            return vec![String::new()];
        }
        if cfg.top_k == 0 {
            return Vec::new();
        }

        let mut results: Vec<(usize, String)> = Vec::new();
        let mut seen: HashSet<String> = HashSet::new();
        let mut opt_len: Option<usize> = None;

        // Fast path: check backward horizon table directly for short optimal solutions.
        if let Some((d, _)) = self.bwd.get(pack_with_rot(&start3, 0)) {
            if let Some(suffix) = self.bwd.reconstruct_suffix(start3, 0) {
                let simp = simplify_moves(&suffix);
                if self.verify_candidate(&start3, &simp) && simp.len() <= cfg.max_depth {
                    let s = format_moves(&simp);
                    if seen.insert(s.clone()) {
                        let len = simp.len();
                        opt_len = Some(len);
                        results.push((len, s));
                    }
                    if d as usize == 1 && cfg.top_k == 1 {
                        return results.into_iter().map(|(_, s)| s).collect();
                    }
                }
            }
        }

        let start_ps = PieceState::from_cube3x3(&start3);
        let h0 = self.heuristic(&start_ps);
        if h0 == UNVISITED {
            return results.into_iter().map(|(_, s)| s).collect();
        }

        let mut nodes = 0usize;
        let mut path: Vec<SearchMove> = Vec::with_capacity(cfg.max_depth);
        let mut bound = opt_len.unwrap_or(h0 as usize);
        let max_depth = cfg.max_depth;
        let complete_bwd = self.bwd.complete_depth;

        while bound <= max_depth {
            if let Some(opt) = opt_len {
                if bound > opt + cfg.slack || results.len() >= cfg.top_k {
                    break;
                }
            }
            if nodes >= cfg.max_nodes {
                break;
            }

            let bwd_target = if bound <= complete_bwd {
                0u8
            } else {
                complete_bwd as u8
            };
            self.dfs(
                start_ps,
                0,
                bound as u8,
                bwd_target,
                u8::MAX,
                &start3,
                cfg,
                &mut path,
                &mut nodes,
                &mut opt_len,
                &mut seen,
                &mut results,
            );

            if let Some(opt) = opt_len {
                if results.len() >= cfg.top_k && bound >= opt {
                    break;
                }
            }
            bound += 1;
        }

        results.sort_by(|a, b| a.0.cmp(&b.0).then_with(|| a.1.cmp(&b.1)));
        if let Some(opt) = results.first().map(|x| x.0) {
            results.retain(|(len, _)| *len <= opt + cfg.slack);
        }
        results.truncate(cfg.top_k);
        results.into_iter().map(|(_, s)| s).collect()
    }

    #[allow(clippy::too_many_arguments)]
    fn dfs(
        &self,
        state: PieceState,
        x_rot: u8,
        rem: u8,
        bwd_target: u8,
        last_face: u8,
        start3: &Cube3x3,
        cfg: &SolveConfig,
        path: &mut Vec<SearchMove>,
        nodes: &mut usize,
        opt_len: &mut Option<usize>,
        seen: &mut HashSet<String>,
        results: &mut Vec<(usize, String)>,
    ) {
        if *nodes >= cfg.max_nodes {
            return;
        }
        if let Some(opt) = *opt_len {
            if results.len() >= cfg.top_k && (path.len() + rem as usize) > opt {
                return;
            }
            if (path.len() + rem as usize) > opt + cfg.slack {
                return;
            }
        }
        *nodes += 1;

        if rem == bwd_target {
            let cube = state.to_cube3x3();
            if bwd_target == 0 {
                if x_rot == 0 && self.target_set.contains(&cube.pack_u128()) {
                    self.record_solution(start3, path, &[], cfg, opt_len, seen, results);
                }
                return;
            }
            let key = pack_with_rot(&cube, x_rot);
            if let Some((d, _)) = self.bwd.get(key) {
                if d <= bwd_target {
                    if let Some(suffix) = self.bwd.reconstruct_suffix(cube, x_rot) {
                        self.record_solution(start3, path, &suffix, cfg, opt_len, seen, results);
                    }
                }
            }
            return;
        }

        let next_rem = rem - 1;
        for i in 0..self.moves.len() {
            let face = self.move_faces[i];
            if face == last_face {
                continue;
            }
            if last_face < 6 && face < 6 && (face / 2) == (last_face / 2) && face < last_face {
                continue;
            }
            let mi = self.move_fixed_idx[i][x_rot as usize];
            let next_rot = self.move_next_rot[i][x_rot as usize];
            let next = state.apply_move(mi, self.c_dst, self.c_delta, self.e_dst, self.e_delta);
            if next_rem > bwd_target && self.exceeds_bound(&next, next_rem) {
                continue;
            }
            path.push(self.moves[i]);
            self.dfs(
                next,
                next_rot,
                next_rem,
                bwd_target,
                face,
                start3,
                cfg,
                path,
                nodes,
                opt_len,
                seen,
                results,
            );
            path.pop();
            if *nodes >= cfg.max_nodes {
                return;
            }
            if let Some(opt) = *opt_len {
                if results.len() >= cfg.top_k && (path.len() + rem as usize) > opt {
                    return;
                }
            }
        }
    }

    #[allow(clippy::too_many_arguments)]
    fn record_solution(
        &self,
        start3: &Cube3x3,
        fwd: &[SearchMove],
        bwd: &[SearchMove],
        cfg: &SolveConfig,
        opt_len: &mut Option<usize>,
        seen: &mut HashSet<String>,
        results: &mut Vec<(usize, String)>,
    ) {
        let mut combined = Vec::with_capacity(fwd.len() + bwd.len());
        combined.extend_from_slice(fwd);
        combined.extend_from_slice(bwd);
        let simp = simplify_moves(&combined);
        let len = simp.len();
        if len > cfg.max_depth {
            return;
        }
        if let Some(opt) = *opt_len {
            if len > opt + cfg.slack {
                return;
            }
        }
        if !self.verify_candidate(start3, &simp) {
            return;
        }
        let s = format_moves(&simp);
        if seen.insert(s.clone()) {
            match opt_len {
                Some(opt) if len < *opt => *opt = len,
                None => *opt_len = Some(len),
                _ => {}
            }
            results.push((len, s));
        }
    }

    #[inline]
    fn verify_candidate(&self, start3: &Cube3x3, moves: &[SearchMove]) -> bool {
        let mut cur = *start3;
        let mut x_rot = 0u8;
        for &sm in moves {
            let (fm, nr) = sm.forward_fixed(x_rot);
            cur = cur.apply_move(fm);
            x_rot = nr;
        }
        x_rot == 0 && cur.is_f2l1_solved() && self.target_set.contains(&cur.pack_u128())
    }
}

/// Solve a slice of canonical 5c/5e cases in parallel using `std::thread::scope`.
/// Every returned alg is guaranteed to satisfy `Cube3x3::from_5c5e(case).apply_alg(alg)`
/// having `is_f2l1_solved() == true` and reaching one of `targets_5c5e`.
pub fn solve_step_3x3(
    cases: &[CanonicalCase],
    targets_5c5e: &[Cube5c5e],
    moves: &[Move],
    cfg: &SolveConfig,
) -> Vec<Vec<String>> {
    let search_moves: Vec<SearchMove> = moves.iter().copied().map(SearchMove::Outer).collect();
    solve_step_3x3_search(cases, targets_5c5e, &search_moves, cfg)
}

pub fn solve_step_3x3_search(
    cases: &[CanonicalCase],
    targets_5c5e: &[Cube5c5e],
    moves: &[SearchMove],
    cfg: &SolveConfig,
) -> Vec<Vec<String>> {
    if cases.is_empty() {
        return Vec::new();
    }
    let solver = Solver3x3::build_search(targets_5c5e, moves.to_vec());
    let num_threads = thread::available_parallelism()
        .map(|n| n.get())
        .unwrap_or(4)
        .min(cases.len())
        .max(1);

    let mut out: Vec<Vec<String>> = vec![Vec::new(); cases.len()];
    if num_threads == 1 {
        for (i, c) in cases.iter().enumerate() {
            out[i] = solver.solve_case(c.state, cfg);
        }
        return out;
    }

    let next_idx = AtomicUsize::new(0);
    let partial: Vec<Vec<(usize, Vec<String>)>> = thread::scope(|scope| {
        let solver_ref = &solver;
        let next_ref = &next_idx;
        let mut handles = Vec::with_capacity(num_threads);
        for _ in 0..num_threads {
            handles.push(scope.spawn(move || {
                let mut local = Vec::new();
                loop {
                    let i = next_ref.fetch_add(1, Ordering::Relaxed);
                    if i >= cases.len() {
                        break;
                    }
                    let algs = solver_ref.solve_case(cases[i].state, cfg);
                    local.push((i, algs));
                }
                local
            }));
        }
        handles.into_iter().map(|h| h.join().unwrap()).collect()
    });

    for chunk in partial {
        for (i, algs) in chunk {
            out[i] = algs;
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::solver::parse_generators;

    #[test]
    fn pruning_tables_under_600kb() {
        let moves = parse_generators(&["R".into(), "U".into(), "D".into()]).unwrap();
        let solver = Solver3x3::build(&[Cube5c5e::solved()], moves);
        let bytes = solver.pruning_table_bytes();
        assert_eq!(bytes, 535_872);
        assert!(bytes < 600_000);
    }

    #[test]
    fn solves_rud_ttll_cases_under_16_moves() {
        let moves = parse_generators(&["R".into(), "U".into(), "D".into()]).unwrap();
        let post_targets: Vec<Cube5c5e> = ["", "U", "U'", "U2"]
            .iter()
            .map(|a| Cube5c5e::solved().apply_alg(a).unwrap())
            .collect();
        let target_set: HashSet<Cube5c5e> = post_targets.iter().copied().collect();
        let solver = Solver3x3::build(&post_targets, moves);
        let cfg = SolveConfig {
            top_k: 3,
            slack: 1,
            max_depth: 18,
            max_nodes: 10_000_000,
        };

        let sample_algs = [
            // Gd-perm (<R, U, D>)
            "R U R' U' D R2 U' R U' R' U R' U R2 D'",
            // Ga-perm (<R, U, D>)
            "R2 U R' U R' U' R U' R2 D U' R' U R D'",
            // Corner-swap TTLL commutator (DFR in U layer)
            "R' D' R U R' D R U'",
            // TTLL with D-layer parking
            "R U2 R' U' R U' R' R' D' R U R' D R",
        ];

        for scr in sample_algs {
            let state3 = Cube3x3::solved().apply_alg(scr).unwrap();
            assert!(state3.is_f2l1_solved(), "scramble broke F2L-1: {}", scr);
            let state5 = state3.to_5c5e().unwrap();
            let algs = solver.solve_case(state5, &cfg);
            assert!(!algs.is_empty(), "failed to solve: {}", scr);
            let best_len = algs[0].split_ascii_whitespace().count();
            assert!(
                best_len <= 16,
                "expected <= 16 HTM for {}, got {} ({})",
                scr,
                best_len,
                algs[0]
            );
            for alg in &algs {
                for tok in alg.split_ascii_whitespace() {
                    let ch = tok.chars().next().unwrap();
                    assert!(matches!(ch, 'R' | 'U' | 'D'), "bad face in {}", alg);
                }
                let end3 = Cube3x3::from_5c5e(state5).apply_alg(alg).unwrap();
                assert!(end3.is_f2l1_solved(), "alg broke F2L-1: {}", alg);
                assert!(target_set.contains(&end3.to_5c5e().unwrap()));
            }
        }
    }

    #[test]
    fn solves_step1_and_step2_parallel_verified() {
        let moves = parse_generators(&["R".into(), "U".into(), "D".into()]).unwrap();
        let post_targets: Vec<Cube5c5e> = ["", "U", "U'", "U2"]
            .iter()
            .map(|a| Cube5c5e::solved().apply_alg(a).unwrap())
            .collect();
        let target_set: HashSet<Cube5c5e> = post_targets.iter().copied().collect();
        let cases: Vec<CanonicalCase> = [
            "R' D' R U R' D R U'",
            "R U R' U R U2 R'",
            "R U2 R' U' R U' R'",
            "R U R' U' D R2 U' R U' R' U R' U R2 D'",
        ]
        .iter()
        .map(|alg| CanonicalCase {
            state: Cube3x3::solved().apply_alg(alg).unwrap().to_5c5e().unwrap(),
            multiplicity: 1,
        })
        .collect();

        let cfg = SolveConfig::default();
        let solved = solve_step_3x3(&cases, &post_targets, &moves, &cfg);
        assert_eq!(solved.len(), cases.len());
        for (c, algs) in cases.iter().zip(solved.iter()) {
            assert!(!algs.is_empty());
            for alg in algs {
                let end3 = Cube3x3::from_5c5e(c.state).apply_alg(alg).unwrap();
                assert!(end3.is_f2l1_solved());
                assert!(target_set.contains(&end3.to_5c5e().unwrap()));
            }
        }
    }

    #[test]
    fn wide_r_apply_and_solve_twisted_ttll() {
        use crate::solver::parse_search_generators;

        // Unbalanced wide r must error.
        assert!(Cube3x3::solved().apply_alg("r U").is_err());
        assert!(Cube5c5e::solved().apply_alg("r' R").is_err());

        // Verified Trangium Twisted ZZ-CT wide-r algorithms preserve F2L-1 and EO.
        let trangium_algs = [
            "r U R' U' r' F R F'",
            "r' U2 B' R2 B U2 r U' R U' R'",
            "R U' R D R' U' R r' U2 r D' R2",
        ];
        for alg in trangium_algs {
            let st3 = Cube3x3::solved().apply_alg(alg).unwrap();
            assert!(st3.is_f2l1_solved(), "F2L-1 broken for {}", alg);
            let st5 = Cube5c5e::solved().apply_alg(alg).unwrap();
            assert_eq!(st3.to_5c5e().unwrap(), st5);
        }

        // Solve Trangium T3 Jb (R U' R D R' U' R r' U2 r D' R2) using <R, U, D, r>.
        let moves = parse_search_generators(&["R".into(), "U".into(), "D".into(), "r".into()])
            .unwrap();
        let post_targets: Vec<Cube5c5e> = ["", "U", "U'", "U2"]
            .iter()
            .map(|a| Cube5c5e::solved().apply_alg(a).unwrap())
            .collect();
        let target_set: HashSet<Cube5c5e> = post_targets.iter().copied().collect();
        let solver = Solver3x3::build_search(&post_targets, moves);
        let cfg = SolveConfig {
            top_k: 3,
            slack: 1,
            max_depth: 16,
            max_nodes: 5_000_000,
        };
        let t3_state = Cube3x3::solved()
            .apply_alg("R U' R D R' U' R r' U2 r D' R2")
            .unwrap()
            .inverse()
            .to_5c5e()
            .unwrap();
        let algs = solver.solve_case(t3_state, &cfg);
        assert!(!algs.is_empty(), "failed to solve T3 Jb with <R,U,D,r>");
        let best_len = algs[0].split_ascii_whitespace().count();
        assert!(best_len <= 13, "expected <= 13 HTM, got {} ({})", best_len, algs[0]);
        for alg in &algs {
            let end3 = Cube3x3::from_5c5e(t3_state).apply_alg(alg).unwrap();
            assert!(end3.is_f2l1_solved(), "F2L-1 broken by {}", alg);
            assert!(target_set.contains(&end3.to_5c5e().unwrap()));
        }
    }
}
