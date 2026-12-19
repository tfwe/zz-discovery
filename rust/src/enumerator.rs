use std::collections::{BTreeMap, BTreeSet};

use crate::cube::{Cube5c5e, EO_STATE_COUNT};
use crate::spec::IntermediateStateSpec;

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct CanonicalCase {
    pub state: Cube5c5e,
    pub multiplicity: u32,
}

#[derive(Clone, Debug)]
pub struct EnumerationResult {
    pub step1_cases: Vec<CanonicalCase>,
    pub step2_cases: Vec<CanonicalCase>,
    pub step1_case_count: usize,
    pub step2_case_count: usize,
    pub total_cases: usize,
    pub step1_skip_rate: f64,
    pub step2_skip_rate: f64,
    pub pruned: bool,
    pub s_mid_mask: Vec<bool>,
}

fn parse_adjust_list(list: &[String]) -> Result<Vec<Cube5c5e>, String> {
    if list.is_empty() {
        return Ok(vec![Cube5c5e::solved()]);
    }
    let mut out = Vec::with_capacity(list.len());
    for s in list {
        out.push(Cube5c5e::solved().apply_alg(s)?);
    }
    Ok(out)
}

pub fn enumerate_spec(
    spec: &IntermediateStateSpec,
    hard_alg_budget: usize,
) -> Result<EnumerationResult, String> {
    let compiled = spec.compile()?;
    let pre_adjusts = parse_adjust_list(&spec.allowed_pre_adjust)?;
    let post_adjusts = parse_adjust_list(&spec.allowed_post_adjust)?;

    // 1. Build S_mid mask over all 583,200 EO+F2L-1 states.
    let mut s_mid_mask = vec![false; EO_STATE_COUNT];
    let mut s_mid_indices: Vec<u32> = Vec::new();
    let mut occ_c = [0u16; 5];
    let mut occ_e = [0u8; 5];

    for idx in 0..EO_STATE_COUNT as u32 {
        let s = Cube5c5e::unrank_eo(idx);
        if compiled.matches(&s) {
            s_mid_mask[idx as usize] = true;
            s_mid_indices.push(idx);
            for slot in 0..5 {
                let cp = s.cp[slot] as usize;
                let co = s.co[slot] as usize;
                occ_c[cp] |= 1u16 << (slot * 3 + co);
                let ep = s.ep[slot] as usize;
                occ_e[ep] |= 1u8 << slot;
            }
        }
    }

    let total_mid = s_mid_indices.len();
    let step1_skip_rate = total_mid as f64 / EO_STATE_COUNT as f64;

    // 2. Step 2: S_mid -> Solved + post_adjust.
    let solved = Cube5c5e::solved();
    let mut solved_target_ranks: BTreeSet<u32> = BTreeSet::new();
    for post in &post_adjusts {
        let target = solved.compose(post);
        if target.is_eo_f2l_minus_1() {
            solved_target_ranks.insert(target.rank_eo());
        }
    }

    let solved_in_mid = s_mid_indices
        .iter()
        .filter(|&&idx| solved_target_ranks.contains(&idx))
        .count();
    let step2_skip_rate = if total_mid == 0 {
        0.0
    } else {
        solved_in_mid as f64 / total_mid as f64
    };

    type LexKey = ([u8; 5], [u8; 5], [u8; 5], [u8; 5]);
    let mut step2_orbits: BTreeMap<LexKey, (Cube5c5e, LexKey, u32)> = BTreeMap::new();

    for &idx in &s_mid_indices {
        if solved_target_ranks.contains(&idx) {
            continue;
        }
        let s = Cube5c5e::unrank_eo(idx);
        let s_key = s.active_lex_key();
        let mut canon_key = s_key;
        for pre in &pre_adjusts {
            let pre_s = pre.compose(&s);
            for post in &post_adjusts {
                let k = pre_s.compose(post).active_lex_key();
                if k < canon_key {
                    canon_key = k;
                }
            }
        }
        match step2_orbits.get_mut(&canon_key) {
            Some((rep, rep_key, mult)) => {
                *mult += 1;
                if s_key < *rep_key {
                    *rep = s;
                    *rep_key = s_key;
                }
            }
            None => {
                step2_orbits.insert(canon_key, (s, s_key, 1));
            }
        }
    }

    let mut step2_cases: Vec<CanonicalCase> = step2_orbits
        .into_values()
        .map(|(state, _, multiplicity)| CanonicalCase {
            state,
            multiplicity,
        })
        .collect();
    step2_cases.sort_by_key(|c| c.state.active_lex_key());

    // 3. Step 1: (EO + F2L-1) \ S_mid -> S_mid via exact left-stabilizer L(S_mid) and pre_adjust.
    let mut edge_eo0_allowed = [0u8; 5];
    for p in 0..5 {
        edge_eo0_allowed[p] = compiled.edge_eo0_slots(p);
    }

    let left_stab: Vec<Cube5c5e> = if total_mid == 0 {
        vec![Cube5c5e::solved()]
    } else {
        let m0 = Cube5c5e::unrank_eo(s_mid_indices[0]);
        let m0_inv = m0.inverse();
        let mut stab = Vec::new();
        let has_coupled_co =
            spec.corner_co_multiset.is_some() || spec.dfr_virtual_twist != 0;
        if has_coupled_co {
            let s_mid_states: Vec<Cube5c5e> = s_mid_indices
                .iter()
                .map(|&idx| Cube5c5e::unrank_eo(idx))
                .collect();
            for m in &s_mid_states {
                let g = m.compose(&m0_inv);
                let ok = s_mid_states
                    .iter()
                    .all(|x| s_mid_mask[g.compose(x).rank_eo() as usize]);
                if ok {
                    stab.push(g);
                }
            }
        } else {
            for &m_idx in &s_mid_indices {
                let g = Cube5c5e::unrank_eo(m_idx).compose(&m0_inv);
                if spec.u_cp_solved && !crate::spec::CompiledSpec::is_u_cp_cyclic(&g.cp) {
                    continue;
                }
                let mut ok = true;
                for p in 0..5 {
                    let q = g.cp[p] as usize;
                    let delta = g.co[p] as usize;
                    let mask = occ_c[p];
                    let mut shifted = 0u16;
                    for b in 0..15 {
                        if (mask & (1u16 << b)) != 0 {
                            let slot = b / 3;
                            let o = b % 3;
                            let new_o = (o + delta) % 3;
                            shifted |= 1u16 << (slot * 3 + new_o);
                        }
                    }
                    if (shifted & !compiled.corner_allowed[q]) != 0 {
                        ok = false;
                        break;
                    }
                }
                if !ok {
                    continue;
                }
                for p in 0..5 {
                    let q = g.ep[p] as usize;
                    if (occ_e[p] & !edge_eo0_allowed[q]) != 0 {
                        ok = false;
                        break;
                    }
                }
                if ok {
                    stab.push(g);
                }
            }
        }
        if stab.is_empty() {
            stab.push(Cube5c5e::solved());
        }
        stab
    };

    let mut visited = s_mid_mask.clone();
    let mut step1_cases: Vec<CanonicalCase> = Vec::new();

    for idx in 0..EO_STATE_COUNT as u32 {
        if visited[idx as usize] {
            continue;
        }
        let s = Cube5c5e::unrank_eo(idx);
        let mut orbit_min_state = s;
        let mut orbit_min_key = s.active_lex_key();
        let mut orbit_count = 0u32;

        // Always visit the seed state first.
        visited[idx as usize] = true;
        orbit_count += 1;

        for g in &left_stab {
            let gs = g.compose(&s);
            for pre in &pre_adjusts {
                let t = gs.compose(pre);
                if !t.is_eo_f2l_minus_1() {
                    continue;
                }
                let t_idx = t.rank_eo() as usize;
                if !visited[t_idx] {
                    visited[t_idx] = true;
                    orbit_count += 1;
                    let k = t.active_lex_key();
                    if k < orbit_min_key {
                        orbit_min_key = k;
                        orbit_min_state = t;
                    }
                }
            }
        }

        step1_cases.push(CanonicalCase {
            state: orbit_min_state,
            multiplicity: orbit_count,
        });
    }
    step1_cases.sort_by_key(|c| c.state.active_lex_key());

    let step1_case_count = step1_cases.len();
    let step2_case_count = step2_cases.len();
    let total_cases = step1_case_count + step2_case_count;
    let pruned = total_cases > hard_alg_budget;

    Ok(EnumerationResult {
        step1_cases,
        step2_cases,
        step1_case_count,
        step2_case_count,
        total_cases,
        step1_skip_rate,
        step2_skip_rate,
        pruned,
        s_mid_mask,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::cube::{ACTIVE_CORNERS, ACTIVE_EDGES};
    use crate::spec::PieceSpec;
    use std::collections::BTreeMap;

    fn make_spec(
        name: &str,
        corner_perm: &str,
        edge_perm: &str,
        dfr_perm: &str,
        piece_separation: Vec<Vec<&str>>,
    ) -> IntermediateStateSpec {
        let mut pieces = BTreeMap::new();
        for &c in &ACTIVE_CORNERS {
            let perm = if c == "DFR" { dfr_perm } else { corner_perm };
            pieces.insert(
                c.to_string(),
                PieceSpec {
                    piece: c.to_string(),
                    perm: perm.to_string(),
                    orient_offset: Some(0),
                    subset: vec![],
                },
            );
        }
        for &e in &ACTIVE_EDGES {
            let perm = if e == "FR" { "solved" } else { edge_perm };
            pieces.insert(
                e.to_string(),
                PieceSpec {
                    piece: e.to_string(),
                    perm: perm.to_string(),
                    orient_offset: Some(0),
                    subset: vec![],
                },
            );
        }
        IntermediateStateSpec {
            name: name.to_string(),
            pieces,
            piece_separation: piece_separation
                .into_iter()
                .map(|g| g.into_iter().map(str::to_string).collect())
                .collect(),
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
    fn enumerates_ocll_7_cases() {
        let spec = make_spec(
            "ocll",
            "ignore",
            "solved",
            "solved",
            vec![vec!["UFR"], vec!["UFL"], vec!["UBL"], vec!["UBR"]],
        );
        let res = enumerate_spec(&spec, 5000).unwrap();
        assert_eq!(res.step2_case_count, 7);
        assert!((res.step2_skip_rate - (1.0 / 27.0)).abs() < 1e-12);
        let sum_mult: u32 = res.step2_cases.iter().map(|c| c.multiplicity).sum();
        assert_eq!(sum_mult, 26);
    }

    #[test]
    fn enumerates_pll_21_cases() {
        let spec = make_spec("pll", "any", "any", "solved", vec![]);
        let res = enumerate_spec(&spec, 5000).unwrap();
        assert_eq!(res.step2_case_count, 21);
        assert!((res.step2_skip_rate - (4.0 / 288.0)).abs() < 1e-12);
        let sum_mult: u32 = res.step2_cases.iter().map(|c| c.multiplicity).sum();
        assert_eq!(sum_mult, 284);
    }

    #[test]
    fn enumerates_ttll_93_cases_and_budget_prunes() {
        let spec = make_spec("ttll", "any", "any", "any", vec![]);
        let res = enumerate_spec(&spec, 220).unwrap();
        assert_eq!(res.step2_case_count, 93);
        assert!((res.step2_skip_rate - (4.0 / 1440.0)).abs() < 1e-12);
        assert!((res.step1_skip_rate - (1440.0 / 583_200.0)).abs() < 1e-12);
        let sum_s2: u32 = res.step2_cases.iter().map(|c| c.multiplicity).sum();
        assert_eq!(sum_s2, 1436);
        let sum_s1: u32 = res.step1_cases.iter().map(|c| c.multiplicity).sum();
        assert_eq!(sum_s1 as usize, EO_STATE_COUNT - 1440);
        assert_eq!(res.total_cases, res.step1_case_count + res.step2_case_count);
        assert!(!res.pruned);

        let pruned = enumerate_spec(&spec, 50).unwrap();
        assert!(pruned.pruned);
    }

    #[test]
    fn enumerates_seed_wv_pll_exact_21_plls() {
        let spec = make_spec("wv_pll", "any", "any", "solved", vec![]);
        let res = enumerate_spec(&spec, 600).unwrap();
        assert_eq!(res.step2_case_count, 21);
        assert_eq!(res.step1_case_count, 509);
        assert_eq!(res.total_cases, 530);
        assert!((res.step2_skip_rate - (4.0 / 288.0)).abs() < 1e-12);
        assert!(!res.pruned);
    }

    #[test]
    fn enumerates_vanilla_zz_ct_exact_104_plus_93() {
        let spec = make_spec("vanilla_zz_ct", "any", "any", "any", vec![]);
        let res = enumerate_spec(&spec, 220).unwrap();
        assert_eq!(res.step1_case_count, 104);
        assert_eq!(res.step2_case_count, 93);
        assert_eq!(res.total_cases, 197);
        assert!(!res.pruned);
    }

    #[test]
    fn enumerates_trangium_twisted_zz_ct_exact_104_plus_93() {
        let mut spec = make_spec("twisted_zz_ct", "any", "any", "any", vec![]);
        spec.dfr_virtual_twist = 2;
        let res = enumerate_spec(&spec, 220).unwrap();
        assert_eq!(res.step1_case_count, 104);
        assert_eq!(res.step2_case_count, 93);
        assert_eq!(res.total_cases, 197);
        assert!((res.step2_skip_rate - (4.0 / 1440.0)).abs() < 1e-12);
        assert!(!res.pruned);

        let mut pll_count = 0usize;
        let mut ttll_count = 0usize;
        for c in &res.step2_cases {
            let s = c.state;
            if s.cp[4] == 4 {
                assert_eq!(s.active_co(), [0, 0, 0, 0, 0]);
                pll_count += 1;
            } else {
                assert_eq!(s.co[4], 2);
                let mut u_co = [s.co[0], s.co[1], s.co[2], s.co[3]];
                u_co.sort_unstable();
                assert_eq!(u_co, [0, 0, 0, 1]);
                ttll_count += 1;
            }
        }
        assert_eq!(pll_count, 21);
        assert_eq!(ttll_count, 72);
    }

    #[test]
    fn enumerates_corner_co_multiset_auf_invariant() {
        let mut spec = make_spec("co_multiset", "any", "any", "any", vec![]);
        spec.pieces.get_mut("DFR").unwrap().orient_offset = Some(2);
        spec.corner_co_multiset = Some([0, 0, 0, 1]);
        let res = enumerate_spec(&spec, 600).unwrap();
        assert_eq!(res.step2_case_count, 360);
        for (idx, &in_mid) in res.s_mid_mask.iter().enumerate() {
            if in_mid {
                let s = Cube5c5e::unrank_eo(idx as u32);
                assert_eq!(s.co[4], 2);
                let mut u_co = [s.co[0], s.co[1], s.co[2], s.co[3]];
                u_co.sort_unstable();
                assert_eq!(u_co, [0, 0, 0, 1]);
            }
        }
    }

    #[test]
    fn enumerates_partial_co_two_corners_none() {
        let mut spec = make_spec(
            "partial_co_2",
            "any",
            "any",
            "solved",
            vec![vec!["UFR", "UBL"], vec!["UFL", "UBR"]],
        );
        spec.pieces.get_mut("FR").unwrap().perm = "solved".to_string();
        spec.pieces.get_mut("UFR").unwrap().orient_offset = None;
        spec.pieces.get_mut("UBL").unwrap().orient_offset = None;
        let res = enumerate_spec(&spec, 2000).unwrap();
        let total_mid = res.s_mid_mask.iter().filter(|&&b| b).count();
        assert_eq!(total_mid, 144);
        let mut seen_pair_co = BTreeSet::new();
        for (idx, &in_mid) in res.s_mid_mask.iter().enumerate() {
            if in_mid {
                let s = Cube5c5e::unrank_eo(idx as u32);
                let sum_co: u32 = s.active_co().iter().map(|&x| x as u32).sum();
                assert_eq!(sum_co % 3, 0);
                let mut p_co = Vec::new();
                for slot in 0..5 {
                    if s.cp[slot] == 0 || s.cp[slot] == 2 {
                        p_co.push((s.cp[slot], s.co[slot]));
                    }
                }
                p_co.sort();
                seen_pair_co.insert(p_co);
            }
        }
        assert_eq!(seen_pair_co.len(), 3);
        let sum_s1: u32 = res.step1_cases.iter().map(|c| c.multiplicity).sum();
        let sum_s2: u32 = res.step2_cases.iter().map(|c| c.multiplicity).sum();
        assert_eq!(sum_s1 as usize + total_mid, EO_STATE_COUNT);
        // Only "" and "U2" preserve [["UFR", "UBL"], ["UFL", "UBR"]].
        assert_eq!(sum_s2 as usize + 2, total_mid);
        assert!((res.step2_skip_rate - (2.0 / 144.0)).abs() < 1e-12);
    }

    #[test]
    fn enumerates_cp_first_2gll_exact_116_plus_84() {
        let mut spec = make_spec("cp_first_2gll", "any", "any", "solved", vec![]);
        spec.u_cp_solved = true;
        spec.step2_gens = vec!["R".into(), "U".into()];
        for c in ["UFR", "UFL", "UBL", "UBR"] {
            spec.pieces.get_mut(c).unwrap().orient_offset = None;
        }
        let res = enumerate_spec(&spec, 220).unwrap();
        assert_eq!(res.step1_case_count, 116);
        assert_eq!(res.step2_case_count, 84);
        assert_eq!(res.total_cases, 200);
        assert!(!res.pruned);
        assert!((res.step2_skip_rate - (4.0 / 1296.0)).abs() < 1e-12);
        let sum_s1: u32 = res.step1_cases.iter().map(|c| c.multiplicity).sum();
        let sum_s2: u32 = res.step2_cases.iter().map(|c| c.multiplicity).sum();
        assert_eq!(sum_s1 as usize, EO_STATE_COUNT - 1296);
        assert_eq!(sum_s2, 1292);
        for c in &res.step2_cases {
            assert!(crate::spec::CompiledSpec::is_u_cp_cyclic(&c.state.cp));
        }
    }

    #[test]
    fn enumerates_cp_first_five_corners_free_co() {
        let mut spec = make_spec("cp_first_5free", "any", "any", "solved", vec![]);
        spec.u_cp_solved = true;
        for c in ACTIVE_CORNERS {
            spec.pieces.get_mut(c).unwrap().orient_offset = None;
        }
        let res = enumerate_spec(&spec, 2000).unwrap();
        let total_mid = res.s_mid_mask.iter().filter(|&&b| b).count();
        assert_eq!(total_mid, 3_888);
        for (idx, &in_mid) in res.s_mid_mask.iter().enumerate() {
            if in_mid {
                let s = Cube5c5e::unrank_eo(idx as u32);
                let sum_co: u32 = s.active_co().iter().map(|&x| x as u32).sum();
                assert_eq!(sum_co % 3, 0);
            }
        }
        let sum_s1: u32 = res.step1_cases.iter().map(|c| c.multiplicity).sum();
        let sum_s2: u32 = res.step2_cases.iter().map(|c| c.multiplicity).sum();
        assert_eq!(sum_s1 as usize + total_mid, EO_STATE_COUNT);
        assert_eq!(sum_s2 as usize + 4, total_mid);
    }
}
