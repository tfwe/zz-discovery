use std::collections::HashSet;

use serde::{Deserialize, Serialize};

use crate::cube::{corner_fwd_tables, edge_fwd_tables, Cube5c5e, Move};
use crate::enumerator::enumerate_spec;
use crate::spec::{CompiledSpec, IntermediateStateSpec};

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
            max_depth: 16,
            max_nodes: 2_000_000,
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

/// True iff every move in `moves` preserves edge orientation (no F or B moves).
pub fn is_eo_preserving_gens(moves: &[Move]) -> bool {
    moves.iter().all(|m| m.face_index() < 4)
}

/// Partial permutation ranking for `K` distinct slots drawn from `0..N`.
#[inline]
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

const C4_MULTS: [u32; 4] = [210, 30, 5, 1]; // 8*7*6*5 = 1,680
const C4_ORI_SIZE: usize = 1_680 * 81; // 136,080

const E5_MULTS: [u32; 5] = [7920, 720, 72, 8, 1]; // 12*11*10*9*8 = 95,040
const E5_SIZE: usize = 95_040;

const E4_MULTS: [u32; 4] = [990, 90, 9, 1]; // 12*11*10*9 = 11,880
const E4_EO_SIZE: usize = 11_880 * 16; // 190,080

#[inline]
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

struct Corner4Table {
    pieces: [usize; 4],
    dist: Vec<u8>,
}

impl Corner4Table {
    fn build(pieces: [usize; 4], targets: &[Cube5c5e], moves: &[Move]) -> Self {
        let (fwd_slot, fwd_delta) = corner_fwd_tables();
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

            for mv in moves {
                let mi = mv.index();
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

struct Edge5PermTable {
    pieces: [usize; 5],
    dist: Vec<u8>,
}

impl Edge5PermTable {
    fn build(pieces: [usize; 5], targets: &[Cube5c5e], moves: &[Move]) -> Self {
        let (fwd_slot, _) = edge_fwd_tables();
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

            for mv in moves {
                let mi = mv.index();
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

struct Edge4EoTable {
    pieces: [usize; 4],
    dist: Vec<u8>,
}

impl Edge4EoTable {
    fn build(pieces: [usize; 4], targets: &[Cube5c5e], moves: &[Move]) -> Self {
        let (fwd_slot, fwd_delta) = edge_fwd_tables();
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

            for mv in moves {
                let mi = mv.index();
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

enum StepSolver {
    EoPreserving {
        moves: Vec<Move>,
        c0123: Corner4Table,
        c4567: Corner4Table,
        e01234: Edge5PermTable,
        e4789b: Edge5PermTable,
        e568ab: Edge5PermTable,
    },
    NonEoSplit {
        moves: Vec<Move>,
        c0123: Corner4Table,
        c4567: Corner4Table,
        e0123: Edge4EoTable,
        e4567: Edge4EoTable,
        e89ab: Edge4EoTable,
    },
}

impl StepSolver {
    fn build(targets: &[Cube5c5e], moves: Vec<Move>) -> Self {
        let c0123 = Corner4Table::build([0, 1, 2, 3], targets, &moves);
        let c4567 = Corner4Table::build([4, 5, 6, 7], targets, &moves);

        if is_eo_preserving_gens(&moves) {
            let e01234 = Edge5PermTable::build([0, 1, 2, 3, 4], targets, &moves);
            let e4789b = Edge5PermTable::build([4, 7, 8, 9, 11], targets, &moves);
            let e568ab = Edge5PermTable::build([5, 6, 8, 10, 11], targets, &moves);
            StepSolver::EoPreserving {
                moves,
                c0123,
                c4567,
                e01234,
                e4789b,
                e568ab,
            }
        } else {
            let e0123 = Edge4EoTable::build([0, 1, 2, 3], targets, &moves);
            let e4567 = Edge4EoTable::build([4, 5, 6, 7], targets, &moves);
            let e89ab = Edge4EoTable::build([8, 9, 10, 11], targets, &moves);
            StepSolver::NonEoSplit {
                moves,
                c0123,
                c4567,
                e0123,
                e4567,
                e89ab,
            }
        }
    }

    fn moves(&self) -> &[Move] {
        match self {
            StepSolver::EoPreserving { moves, .. } | StepSolver::NonEoSplit { moves, .. } => moves,
        }
    }

    #[inline]
    fn heuristic(&self, state: &Cube5c5e) -> u8 {
        let (cpos, cori) = corner_positions_oris(state);
        match self {
            StepSolver::EoPreserving {
                c0123,
                c4567,
                e01234,
                e4789b,
                e568ab,
                ..
            } => {
                let (epos, _) = edge_positions_oris(state);
                let mut h = c0123.lookup(&cpos, &cori);
                h = h.max(c4567.lookup(&cpos, &cori));
                h = h.max(e01234.lookup(&epos));
                h = h.max(e4789b.lookup(&epos));
                h = h.max(e568ab.lookup(&epos));
                h
            }
            StepSolver::NonEoSplit {
                c0123,
                c4567,
                e0123,
                e4567,
                e89ab,
                ..
            } => {
                let (epos, eori) = edge_positions_oris(state);
                let mut h = c0123.lookup(&cpos, &cori);
                h = h.max(c4567.lookup(&cpos, &cori));
                h = h.max(e0123.lookup(&epos, &eori));
                h = h.max(e4567.lookup(&epos, &eori));
                h = h.max(e89ab.lookup(&epos, &eori));
                h
            }
        }
    }

    /// Solve `start` into any state satisfying `is_target`, returning up to `cfg.top_k`
    /// distinct, verified algorithm strings.
    fn solve_case<F>(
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

        let h0 = self.heuristic(&start);
        if h0 == u8::MAX {
            return Vec::new();
        }

        let mut solutions: Vec<String> = Vec::new();
        let mut seen: HashSet<String> = HashSet::new();
        let mut path: Vec<Move> = Vec::with_capacity(cfg.max_depth);
        let mut nodes: usize = 0;
        let mut opt_depth: Option<usize> = None;

        let mut bound = h0 as usize;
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
                cfg,
                &start,
                is_target,
                &mut opt_depth,
                &mut solutions,
                &mut seen,
            );
            if solutions.len() >= cfg.top_k || nodes >= cfg.max_nodes {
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
        cfg: &SolveConfig,
        start: &Cube5c5e,
        is_target: &F,
        opt_depth: &mut Option<usize>,
        solutions: &mut Vec<String>,
        seen: &mut HashSet<String>,
    ) where
        F: Fn(&Cube5c5e) -> bool,
    {
        if solutions.len() >= cfg.top_k || *nodes >= cfg.max_nodes {
            return;
        }

        *nodes += 1;
        let h = self.heuristic(&state);
        if h == u8::MAX || depth + (h as usize) > bound {
            return;
        }

        if depth == bound {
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
                                *opt_depth = Some(depth);
                            }
                            seen.insert(alg.clone());
                            solutions.push(alg);
                        }
                    }
                }
            }
            return;
        }

        for &mv in self.moves() {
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
                cfg,
                start,
                is_target,
                opt_depth,
                solutions,
                seen,
            );
            path.pop();
            if solutions.len() >= cfg.top_k || *nodes >= cfg.max_nodes {
                return;
            }
        }
    }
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
    let step1_moves = parse_generators(&spec.step1_gens)?;
    let step2_moves = parse_generators(&spec.step2_gens)?;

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
        let s1_solver = StepSolver::build(&s1_targets, step1_moves);
        let is_s1_target = |s: &Cube5c5e| s.is_eo_f2l_minus_1() && compiled.matches(s);

        for case in &enum_res.step1_cases[..limit1] {
            let algs = s1_solver.solve_case(case.state, cfg, &is_s1_target);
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
        let s2_solver = StepSolver::build(&s2_targets, step2_moves);
        let target_set: HashSet<Cube5c5e> = s2_targets.iter().copied().collect();
        let is_s2_target = |s: &Cube5c5e| target_set.contains(s);

        for case in &enum_res.step2_cases[..limit2] {
            let algs = s2_solver.solve_case(case.state, cfg, &is_s2_target);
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

        let mut pieces = BTreeMap::new();
        for &c in &ACTIVE_CORNERS {
            pieces.insert(
                c.to_string(),
                PieceSpec {
                    piece: c.to_string(),
                    perm: "any".to_string(),
                    orient_offset: 0,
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
                    orient_offset: 0,
                    subset: vec![],
                },
            );
        }
        let spec = IntermediateStateSpec {
            name: "ttll".to_string(),
            pieces,
            piece_separation: vec![],
            step1_gens: vec!["R".into(), "U".into(), "D".into()],
            step2_gens: vec!["R".into(), "U".into(), "D".into()],
            allowed_pre_adjust: vec!["".into(), "U".into(), "U'".into(), "U2".into()],
            allowed_post_adjust: vec!["".into(), "U".into(), "U'".into(), "U2".into()],
        };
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
}
