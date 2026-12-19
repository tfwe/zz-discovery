use std::sync::OnceLock;

use crate::cube::{Cube5c5e, Move, SearchMove};

/// Quarter-turn clockwise corner transitions `(dst, src, delta)` matching `Cube5c5e`:
///   next_cp[dst] = cp[src]
///   next_co[dst] = (co[src] + delta) % 3
/// Face order: 0=U, 1=D, 2=R, 3=L, 4=F, 5=B.
const CORNER_MOVES: [[(usize, usize, u8); 4]; 6] = [
    [(1, 0, 0), (2, 1, 0), (3, 2, 0), (0, 3, 0)], // U
    [(7, 4, 0), (6, 7, 0), (5, 6, 0), (4, 5, 0)], // D
    [(0, 4, 2), (3, 0, 1), (7, 3, 2), (4, 7, 1)], // R
    [(1, 2, 1), (5, 1, 2), (6, 5, 1), (2, 6, 2)], // L
    [(0, 1, 1), (4, 0, 2), (5, 4, 1), (1, 5, 2)], // F
    [(2, 3, 1), (6, 2, 2), (7, 6, 1), (3, 7, 2)], // B
];

/// Quarter-turn clockwise edge transitions `(dst, src, delta)` matching `Cube5c5e`:
///   next_ep[dst] = ep[src]
///   next_eo[dst] = (eo[src] + delta) % 2
/// Face order: 0=U, 1=D, 2=R, 3=L, 4=F, 5=B.
const EDGE_MOVES: [[(usize, usize, u8); 4]; 6] = [
    [(1, 0, 0), (2, 1, 0), (3, 2, 0), (0, 3, 0)], // U
    [(11, 8, 0), (10, 11, 0), (9, 10, 0), (8, 9, 0)], // D
    [(3, 4, 0), (7, 3, 0), (11, 7, 0), (4, 11, 0)], // R
    [(1, 6, 0), (5, 1, 0), (9, 5, 0), (6, 9, 0)], // L
    [(4, 0, 1), (8, 4, 1), (5, 8, 1), (0, 5, 1)], // F
    [(6, 2, 1), (10, 6, 1), (7, 10, 1), (2, 7, 1)], // B
];

/// Full 8-corner / 12-edge 3x3 cube state extending `Cube5c5e`.
///
/// Corners: `0=UFR, 1=UFL, 2=UBL, 3=UBR, 4=DFR, 5=DFL, 6=DBL, 7=DBR`.
/// Edges:   `0=UF, 1=UL, 2=UB, 3=UR, 4=FR, 5=FL, 6=BL, 7=BR, 8=DF, 9=DL, 10=DB, 11=DR`.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub struct Cube3x3 {
    pub cp: [u8; 8],
    pub co: [u8; 8],
    pub ep: [u8; 12],
    pub eo: [u8; 12],
}

pub struct PieceMoveTables {
    /// For a corner currently in slot `src`, after applying move `mv` it moves to `c_dst[mv][src]`.
    pub c_dst: [[u8; 8]; 18],
    /// Orientation delta (mod 3) added when that corner moves under `mv`.
    pub c_delta: [[u8; 8]; 18],
    /// For an edge currently in slot `src`, after applying move `mv` it moves to `e_dst[mv][src]`.
    pub e_dst: [[u8; 12]; 18],
    /// Orientation delta (mod 2) XORed when that edge moves under `mv`.
    pub e_delta: [[u8; 12]; 18],
}

fn move_tables() -> &'static [Cube3x3; 18] {
    static TABLES: OnceLock<[Cube3x3; 18]> = OnceLock::new();
    TABLES.get_or_init(|| {
        let mut arr = [Cube3x3::solved(); 18];
        for mv in Move::ALL {
            arr[mv.index()] = Cube3x3::build_move_state(mv);
        }
        arr
    })
}

fn piece_move_tables() -> &'static PieceMoveTables {
    static TABLES: OnceLock<PieceMoveTables> = OnceLock::new();
    TABLES.get_or_init(|| {
        let mut c_dst = [[0u8; 8]; 18];
        let mut c_delta = [[0u8; 8]; 18];
        let mut e_dst = [[0u8; 12]; 18];
        let mut e_delta = [[0u8; 12]; 18];

        let moves = move_tables();
        for mv in Move::ALL {
            let mi = mv.index();
            let ms = &moves[mi];
            // In `ms`, slot `dst` receives piece `src = ms.cp[dst]` with orientation `ms.co[dst]`.
            for dst in 0..8usize {
                let src = ms.cp[dst] as usize;
                c_dst[mi][src] = dst as u8;
                c_delta[mi][src] = ms.co[dst];
            }
            for dst in 0..12usize {
                let src = ms.ep[dst] as usize;
                e_dst[mi][src] = dst as u8;
                e_delta[mi][src] = ms.eo[dst];
            }
        }

        PieceMoveTables {
            c_dst,
            c_delta,
            e_dst,
            e_delta,
        }
    })
}

pub fn corner_move_dst() -> &'static [[u8; 8]; 18] {
    &piece_move_tables().c_dst
}

pub fn corner_move_delta() -> &'static [[u8; 8]; 18] {
    &piece_move_tables().c_delta
}

pub fn edge_move_dst() -> &'static [[u8; 12]; 18] {
    &piece_move_tables().e_dst
}

pub fn edge_move_delta() -> &'static [[u8; 12]; 18] {
    &piece_move_tables().e_delta
}

impl Cube3x3 {
    pub const fn solved() -> Self {
        Cube3x3 {
            cp: [0, 1, 2, 3, 4, 5, 6, 7],
            co: [0; 8],
            ep: [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11],
            eo: [0; 12],
        }
    }

    pub const fn from_5c5e(s: Cube5c5e) -> Self {
        Cube3x3 {
            cp: [s.cp[0], s.cp[1], s.cp[2], s.cp[3], s.cp[4], 5, 6, 7],
            co: [s.co[0], s.co[1], s.co[2], s.co[3], s.co[4], 0, 0, 0],
            ep: [
                s.ep[0], s.ep[1], s.ep[2], s.ep[3], s.ep[4], 5, 6, 7, 8, 9, 10, 11,
            ],
            eo: [s.eo[0], s.eo[1], s.eo[2], s.eo[3], s.eo[4], 0, 0, 0, 0, 0, 0, 0],
        }
    }

    #[inline]
    pub fn is_f2l1_solved(&self) -> bool {
        self.cp[5] == 5
            && self.cp[6] == 6
            && self.cp[7] == 7
            && self.co[5] == 0
            && self.co[6] == 0
            && self.co[7] == 0
            && self.ep[5] == 5
            && self.ep[6] == 6
            && self.ep[7] == 7
            && self.ep[8] == 8
            && self.ep[9] == 9
            && self.ep[10] == 10
            && self.ep[11] == 11
            && self.eo[5] == 0
            && self.eo[6] == 0
            && self.eo[7] == 0
            && self.eo[8] == 0
            && self.eo[9] == 0
            && self.eo[10] == 0
            && self.eo[11] == 0
    }

    #[inline]
    pub fn to_5c5e(&self) -> Option<Cube5c5e> {
        if !self.is_f2l1_solved() {
            return None;
        }
        Some(Cube5c5e::from_active(
            [self.cp[0], self.cp[1], self.cp[2], self.cp[3], self.cp[4]],
            [self.co[0], self.co[1], self.co[2], self.co[3], self.co[4]],
            [self.ep[0], self.ep[1], self.ep[2], self.ep[3], self.ep[4]],
            [self.eo[0], self.eo[1], self.eo[2], self.eo[3], self.eo[4]],
        ))
    }

    #[inline]
    pub fn is_solved(&self) -> bool {
        *self == Cube3x3::solved()
    }

    fn build_move_state(mv: Move) -> Self {
        let face = mv.face_index() as usize;
        let turns = mv.turns();
        let mut cp = [0u8, 1, 2, 3, 4, 5, 6, 7];
        let mut co = [0u8; 8];
        let mut ep = [0u8, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11];
        let mut eo = [0u8; 12];

        for _ in 0..turns {
            let mut next_cp = cp;
            let mut next_co = co;
            for &(dst, src, delta) in &CORNER_MOVES[face] {
                next_cp[dst] = cp[src];
                next_co[dst] = (co[src] + delta) % 3;
            }
            cp = next_cp;
            co = next_co;

            let mut next_ep = ep;
            let mut next_eo = eo;
            for &(dst, src, delta) in &EDGE_MOVES[face] {
                next_ep[dst] = ep[src];
                next_eo[dst] = (eo[src] + delta) % 2;
            }
            ep = next_ep;
            eo = next_eo;
        }

        Cube3x3 { cp, co, ep, eo }
    }

    /// Group product `self * other`: equals applying `other`'s alg after `self`'s alg.
    #[inline]
    pub fn compose(&self, other: &Self) -> Self {
        let mut cp = [0u8; 8];
        let mut co = [0u8; 8];
        for i in 0..8 {
            let s = other.cp[i] as usize;
            cp[i] = self.cp[s];
            co[i] = (self.co[s] + other.co[i]) % 3;
        }
        let mut ep = [0u8; 12];
        let mut eo = [0u8; 12];
        for i in 0..12 {
            let s = other.ep[i] as usize;
            ep[i] = self.ep[s];
            eo[i] = (self.eo[s] + other.eo[i]) % 2;
        }
        Cube3x3 { cp, co, ep, eo }
    }

    pub fn inverse(&self) -> Self {
        let mut cp = [0u8; 8];
        let mut co = [0u8; 8];
        for i in 0..8 {
            let p = self.cp[i] as usize;
            cp[p] = i as u8;
            co[p] = (3 - self.co[i]) % 3;
        }
        let mut ep = [0u8; 12];
        let mut eo = [0u8; 12];
        for i in 0..12 {
            let p = self.ep[i] as usize;
            ep[p] = i as u8;
            eo[p] = self.eo[i];
        }
        Cube3x3 { cp, co, ep, eo }
    }

    #[inline]
    pub fn apply_move(&self, mv: Move) -> Self {
        let other = &move_tables()[mv.index()];
        self.compose(other)
    }

    pub fn apply_alg(&self, alg: &str) -> Result<Self, String> {
        let mut state = *self;
        let mut x_rot = 0u8;
        for token in alg.split_ascii_whitespace() {
            let sm = SearchMove::from_str(token)?;
            let (fixed_mv, next_rot) = sm.forward_fixed(x_rot);
            state = state.apply_move(fixed_mv);
            x_rot = next_rot;
        }
        if x_rot != 0 {
            return Err(format!(
                "Unbalanced wide r rotation in alg (net x_rot={})",
                x_rot
            ));
        }
        Ok(state)
    }

    /// Lossless 100-bit packing of the full 8-corner / 12-edge cube state.
    /// Top 28 bits are always zero so `u128::MAX` is a guaranteed empty sentinel.
    #[inline]
    pub fn pack_u128(&self) -> u128 {
        let mut bits: u128 = 0;
        for i in 0..8 {
            bits |= (self.cp[i] as u128) << (i * 3);
        }
        for i in 0..8 {
            bits |= (self.co[i] as u128) << (24 + i * 2);
        }
        for i in 0..12 {
            bits |= (self.ep[i] as u128) << (40 + i * 4);
        }
        for i in 0..12 {
            bits |= (self.eo[i] as u128) << (88 + i);
        }
        bits
    }

    #[inline]
    pub fn unpack_u128(bits: u128) -> Self {
        let mut cp = [0u8; 8];
        let mut co = [0u8; 8];
        let mut ep = [0u8; 12];
        let mut eo = [0u8; 12];
        for i in 0..8 {
            cp[i] = ((bits >> (i * 3)) & 0x7) as u8;
        }
        for i in 0..8 {
            co[i] = ((bits >> (24 + i * 2)) & 0x3) as u8;
        }
        for i in 0..12 {
            ep[i] = ((bits >> (40 + i * 4)) & 0xf) as u8;
        }
        for i in 0..12 {
            eo[i] = ((bits >> (88 + i)) & 0x1) as u8;
        }
        Cube3x3 { cp, co, ep, eo }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn all_six_quarter_turns_have_exact_order_four() {
        let solved = Cube3x3::solved();
        for mv in [Move::R, Move::U, Move::F, Move::D, Move::L, Move::B] {
            let mut s = solved;
            for step in 1..=3 {
                s = s.apply_move(mv);
                assert_ne!(s, solved, "{:?}^{} should not be solved", mv, step);
            }
            s = s.apply_move(mv);
            assert_eq!(s, solved, "{:?}^4 should be solved", mv);
        }
    }

    #[test]
    fn sexy_6_and_ru_105_identities() {
        let solved = Cube3x3::solved();
        let sexy = solved.apply_alg("R U R' U'").unwrap();
        let mut s = solved;
        for _ in 0..6 {
            s = s.compose(&sexy);
        }
        assert_eq!(s, solved);

        let ru = solved.apply_alg("R U").unwrap();
        let mut t = solved;
        for _ in 0..105 {
            t = t.compose(&ru);
        }
        assert_eq!(t, solved);
    }

    #[test]
    fn t_perm_has_order_2_and_preserves_f2l1() {
        let alg = "R U R' U' R' F R2 U' R' U' R U R' F'";
        let t = Cube3x3::solved().apply_alg(alg).unwrap();
        assert!(t.is_f2l1_solved());
        assert_ne!(t, Cube3x3::solved());
        assert_eq!(t.compose(&t), Cube3x3::solved());
    }

    #[test]
    fn real_rud_ttll_alg_parks_dfr_and_preserves_f2l1() {
        let alg = "R U R' U' D R2 U' R U' R' U R' U R2 D'";
        let mid = Cube3x3::solved().apply_alg("R U R' U' D").unwrap();
        assert!(!mid.is_f2l1_solved(), "D move must break F2L-1 mid-alg");
        assert!(mid.to_5c5e().is_none());

        let end3 = Cube3x3::solved().apply_alg(alg).unwrap();
        assert!(end3.is_f2l1_solved());
        let end5_from_3 = end3.to_5c5e().unwrap();
        let end5 = Cube5c5e::solved().apply_alg(alg).unwrap();
        assert_eq!(end5_from_3.active_lex_key(), end5.active_lex_key());
    }

    #[test]
    fn pack_unpack_and_piece_move_tables_match_apply_move() {
        let c_dst = corner_move_dst();
        let c_delta = corner_move_delta();
        let e_dst = edge_move_dst();
        let e_delta = edge_move_delta();

        let base = Cube3x3::solved()
            .apply_alg("R U D' F2 L' B R2 U' F")
            .unwrap();
        let packed = base.pack_u128();
        assert_eq!(packed >> 100, 0);
        assert_eq!(Cube3x3::unpack_u128(packed), base);

        // Build piece-indexed representation of `base`.
        let mut c_pos = [0u8; 8];
        let mut c_ori = [0u8; 8];
        for slot in 0..8 {
            let piece = base.cp[slot] as usize;
            c_pos[piece] = slot as u8;
            c_ori[piece] = base.co[slot];
        }
        let mut e_pos = [0u8; 12];
        let mut e_ori = [0u8; 12];
        for slot in 0..12 {
            let piece = base.ep[slot] as usize;
            e_pos[piece] = slot as u8;
            e_ori[piece] = base.eo[slot];
        }

        for mv in Move::ALL {
            let mi = mv.index();
            let expected = base.apply_move(mv);
            let mut got = Cube3x3::solved();
            for piece in 0..8 {
                let s = c_pos[piece] as usize;
                let ns = c_dst[mi][s] as usize;
                let no = (c_ori[piece] + c_delta[mi][s]) % 3;
                got.cp[ns] = piece as u8;
                got.co[ns] = no;
            }
            for piece in 0..12 {
                let s = e_pos[piece] as usize;
                let ns = e_dst[mi][s] as usize;
                let no = e_ori[piece] ^ e_delta[mi][s];
                got.ep[ns] = piece as u8;
                got.eo[ns] = no;
            }
            assert_eq!(got, expected, "piece move table mismatch for {:?}", mv);
        }
    }
}
