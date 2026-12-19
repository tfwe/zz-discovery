use std::sync::OnceLock;

pub const EO_STATE_COUNT: usize = 583_200;
pub const FULL_SPACE_SIZE: usize = 9_331_200; // 583_200 * 16
pub const CORNER_RANK_COUNT: usize = 9_720;
pub const EDGE_RANK_COUNT: usize = 1_920;

pub const ACTIVE_CORNERS: [&str; 5] = ["UFR", "UFL", "UBL", "UBR", "DFR"];
pub const ACTIVE_EDGES: [&str; 5] = ["UF", "UL", "UB", "UR", "FR"];

const FACT_5: [u32; 5] = [24, 6, 2, 1, 1];

/// Quarter-turn clockwise corner transitions `(dst, src, delta)` matching
/// `src/zz_discovery/recognition.py` exactly:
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

/// Quarter-turn clockwise edge transitions `(dst, src, delta)` matching
/// `src/zz_discovery/recognition.py` exactly:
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

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub enum Move {
    U,
    UPrime,
    U2,
    D,
    DPrime,
    D2,
    R,
    RPrime,
    R2,
    L,
    LPrime,
    L2,
    F,
    FPrime,
    F2,
    B,
    BPrime,
    B2,
}

impl Move {
    pub const ALL: [Move; 18] = [
        Move::U,
        Move::UPrime,
        Move::U2,
        Move::D,
        Move::DPrime,
        Move::D2,
        Move::R,
        Move::RPrime,
        Move::R2,
        Move::L,
        Move::LPrime,
        Move::L2,
        Move::F,
        Move::FPrime,
        Move::F2,
        Move::B,
        Move::BPrime,
        Move::B2,
    ];

    pub fn from_str(s: &str) -> Result<Self, String> {
        match s {
            "U" => Ok(Move::U),
            "U'" => Ok(Move::UPrime),
            "U2" => Ok(Move::U2),
            "D" => Ok(Move::D),
            "D'" => Ok(Move::DPrime),
            "D2" => Ok(Move::D2),
            "R" => Ok(Move::R),
            "R'" => Ok(Move::RPrime),
            "R2" => Ok(Move::R2),
            "L" => Ok(Move::L),
            "L'" => Ok(Move::LPrime),
            "L2" => Ok(Move::L2),
            "F" => Ok(Move::F),
            "F'" => Ok(Move::FPrime),
            "F2" => Ok(Move::F2),
            "B" => Ok(Move::B),
            "B'" => Ok(Move::BPrime),
            "B2" => Ok(Move::B2),
            other => Err(format!("Invalid move token: {:?}", other)),
        }
    }

    pub fn as_str(&self) -> &'static str {
        match self {
            Move::U => "U",
            Move::UPrime => "U'",
            Move::U2 => "U2",
            Move::D => "D",
            Move::DPrime => "D'",
            Move::D2 => "D2",
            Move::R => "R",
            Move::RPrime => "R'",
            Move::R2 => "R2",
            Move::L => "L",
            Move::LPrime => "L'",
            Move::L2 => "L2",
            Move::F => "F",
            Move::FPrime => "F'",
            Move::F2 => "F2",
            Move::B => "B",
            Move::BPrime => "B'",
            Move::B2 => "B2",
        }
    }

    pub fn inverse(&self) -> Move {
        match self {
            Move::U => Move::UPrime,
            Move::UPrime => Move::U,
            Move::U2 => Move::U2,
            Move::D => Move::DPrime,
            Move::DPrime => Move::D,
            Move::D2 => Move::D2,
            Move::R => Move::RPrime,
            Move::RPrime => Move::R,
            Move::R2 => Move::R2,
            Move::L => Move::LPrime,
            Move::LPrime => Move::L,
            Move::L2 => Move::L2,
            Move::F => Move::FPrime,
            Move::FPrime => Move::F,
            Move::F2 => Move::F2,
            Move::B => Move::BPrime,
            Move::BPrime => Move::B,
            Move::B2 => Move::B2,
        }
    }

    /// Face index: 0=U, 1=D, 2=R, 3=L, 4=F, 5=B.
    /// Opposite faces are adjacent pairs: (0,1), (2,3), (4,5).
    pub fn face_index(&self) -> u8 {
        (self.index() / 3) as u8
    }

    pub fn turns(&self) -> u8 {
        match self.index() % 3 {
            0 => 1,
            1 => 3,
            _ => 2,
        }
    }

    pub fn index(&self) -> usize {
        *self as usize
    }

    pub fn apply(&self, s: Cube5c5e) -> Cube5c5e {
        s.apply_move(*self)
    }
}

/// Map an outer-face index (0=U, 1=D, 2=R, 3=L, 4=F, 5=B) through `x_rot` (0..4)
/// cumulative `x` rotations so a user move on face `f` after `x_rot` wide-r moves
/// acts on fixed-center face `map_face_x(f, x_rot)`.
#[inline]
pub const fn map_face_x(face_idx: u8, x_rot: u8) -> u8 {
    // Cycle: U(0) -> F(4) -> D(1) -> B(5) -> U(0); R(2), L(3) fixed.
    const TABLE: [[u8; 6]; 4] = [
        [0, 1, 2, 3, 4, 5],
        [4, 5, 2, 3, 1, 0],
        [1, 0, 2, 3, 5, 4],
        [5, 4, 2, 3, 0, 1],
    ];
    TABLE[(x_rot & 3) as usize][face_idx as usize]
}

#[inline]
pub fn map_move_x(mv: Move, x_rot: u8) -> Move {
    let new_face = map_face_x(mv.face_index(), x_rot) as usize;
    let mod_idx = mv.index() % 3;
    Move::ALL[new_face * 3 + mod_idx]
}

/// A search/algorithm move: either one of the 18 outer-face HTM moves (0..18)
/// or wide `r` moves `r` (18), `r'` (19), `r2` (20).
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub enum SearchMove {
    Outer(Move),
    RWide,
    RWidePrime,
    RWide2,
}

impl SearchMove {
    pub const ALL: [SearchMove; 21] = [
        SearchMove::Outer(Move::U),
        SearchMove::Outer(Move::UPrime),
        SearchMove::Outer(Move::U2),
        SearchMove::Outer(Move::D),
        SearchMove::Outer(Move::DPrime),
        SearchMove::Outer(Move::D2),
        SearchMove::Outer(Move::R),
        SearchMove::Outer(Move::RPrime),
        SearchMove::Outer(Move::R2),
        SearchMove::Outer(Move::L),
        SearchMove::Outer(Move::LPrime),
        SearchMove::Outer(Move::L2),
        SearchMove::Outer(Move::F),
        SearchMove::Outer(Move::FPrime),
        SearchMove::Outer(Move::F2),
        SearchMove::Outer(Move::B),
        SearchMove::Outer(Move::BPrime),
        SearchMove::Outer(Move::B2),
        SearchMove::RWide,
        SearchMove::RWidePrime,
        SearchMove::RWide2,
    ];

    pub fn from_str(s: &str) -> Result<Self, String> {
        match s {
            "r" => Ok(SearchMove::RWide),
            "r'" => Ok(SearchMove::RWidePrime),
            "r2" => Ok(SearchMove::RWide2),
            other => Move::from_str(other).map(SearchMove::Outer),
        }
    }

    pub fn as_str(&self) -> &'static str {
        match self {
            SearchMove::Outer(m) => m.as_str(),
            SearchMove::RWide => "r",
            SearchMove::RWidePrime => "r'",
            SearchMove::RWide2 => "r2",
        }
    }

    #[inline]
    pub fn index(&self) -> usize {
        match self {
            SearchMove::Outer(m) => m.index(),
            SearchMove::RWide => 18,
            SearchMove::RWidePrime => 19,
            SearchMove::RWide2 => 20,
        }
    }

    /// Group index: 0..6 for outer faces (U,D,R,L,F,B), 6 for wide `r`.
    #[inline]
    pub fn face_index(&self) -> u8 {
        match self {
            SearchMove::Outer(m) => m.face_index(),
            SearchMove::RWide | SearchMove::RWidePrime | SearchMove::RWide2 => 6,
        }
    }

    #[inline]
    pub fn turns(&self) -> u8 {
        match self {
            SearchMove::Outer(m) => m.turns(),
            SearchMove::RWide => 1,
            SearchMove::RWidePrime => 3,
            SearchMove::RWide2 => 2,
        }
    }

    /// Forward fixed-center outer move and resulting `x_rot` from `x_rot`.
    #[inline]
    pub fn forward_fixed(&self, x_rot: u8) -> (Move, u8) {
        match self {
            SearchMove::Outer(m) => (map_move_x(*m, x_rot), x_rot),
            SearchMove::RWide => (Move::L, (x_rot + 1) & 3),
            SearchMove::RWidePrime => (Move::LPrime, (x_rot + 3) & 3),
            SearchMove::RWide2 => (Move::L2, (x_rot + 2) & 3),
        }
    }

    /// Backward fixed-center inverse outer move and previous `x_rot` from `x_rot_after`.
    #[inline]
    pub fn backward_fixed(&self, x_rot_after: u8) -> (Move, u8) {
        match self {
            SearchMove::Outer(m) => (map_move_x(*m, x_rot_after).inverse(), x_rot_after),
            SearchMove::RWide => (Move::LPrime, (x_rot_after + 3) & 3),
            SearchMove::RWidePrime => (Move::L, (x_rot_after + 1) & 3),
            SearchMove::RWide2 => (Move::L2, (x_rot_after + 2) & 3),
        }
    }
}

/// Full 8-corner / 12-edge cube state backing the 5c/5e active projection.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub struct Cube5c5e {
    pub cp: [u8; 8],
    pub co: [u8; 8],
    pub ep: [u8; 12],
    pub eo: [u8; 12],
}

fn move_tables() -> &'static [Cube5c5e; 18] {
    static TABLES: OnceLock<[Cube5c5e; 18]> = OnceLock::new();
    TABLES.get_or_init(|| {
        let mut arr = [Cube5c5e::solved(); 18];
        for mv in Move::ALL {
            arr[mv.index()] = Cube5c5e::build_move_state(mv);
        }
        arr
    })
}

impl Cube5c5e {
    pub const fn solved() -> Self {
        Cube5c5e {
            cp: [0, 1, 2, 3, 4, 5, 6, 7],
            co: [0; 8],
            ep: [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11],
            eo: [0; 12],
        }
    }

    pub const fn from_active(cp: [u8; 5], co: [u8; 5], ep: [u8; 5], eo: [u8; 5]) -> Self {
        Cube5c5e {
            cp: [cp[0], cp[1], cp[2], cp[3], cp[4], 5, 6, 7],
            co: [co[0], co[1], co[2], co[3], co[4], 0, 0, 0],
            ep: [
                ep[0], ep[1], ep[2], ep[3], ep[4], 5, 6, 7, 8, 9, 10, 11,
            ],
            eo: [eo[0], eo[1], eo[2], eo[3], eo[4], 0, 0, 0, 0, 0, 0, 0],
        }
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

        Cube5c5e { cp, co, ep, eo }
    }

    pub fn active_cp(&self) -> [u8; 5] {
        [self.cp[0], self.cp[1], self.cp[2], self.cp[3], self.cp[4]]
    }

    pub fn active_co(&self) -> [u8; 5] {
        [self.co[0], self.co[1], self.co[2], self.co[3], self.co[4]]
    }

    pub fn active_ep(&self) -> [u8; 5] {
        [self.ep[0], self.ep[1], self.ep[2], self.ep[3], self.ep[4]]
    }

    pub fn active_eo(&self) -> [u8; 5] {
        [self.eo[0], self.eo[1], self.eo[2], self.eo[3], self.eo[4]]
    }

    pub fn active_lex_key(&self) -> ([u8; 5], [u8; 5], [u8; 5], [u8; 5]) {
        (
            self.active_cp(),
            self.active_co(),
            self.active_ep(),
            self.active_eo(),
        )
    }

    pub fn is_f2l_minus_1_solved(&self) -> bool {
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

    pub fn is_eo_f2l_minus_1(&self) -> bool {
        self.is_f2l_minus_1_solved()
            && self.eo[0] == 0
            && self.eo[1] == 0
            && self.eo[2] == 0
            && self.eo[3] == 0
            && self.eo[4] == 0
    }

    pub fn is_solved(&self) -> bool {
        *self == Cube5c5e::solved()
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
        Cube5c5e { cp, co, ep, eo }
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
        Cube5c5e { cp, co, ep, eo }
    }

    #[inline]
    pub fn apply_move(&self, mv: Move) -> Self {
        self.compose(&move_tables()[mv.index()])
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

    /// Corner-perm + corner-orient + parity-matched edge-perm index in `0..583_200`,
    /// ignoring edge orientation bits.
    #[inline]
    pub fn rank_eo_ignore_eo(&self) -> u32 {
        debug_assert!(self.is_f2l_minus_1_solved());
        let cp_rank = lehmer_rank_5(&self.active_cp());
        let co_rank = encode_co_4(&self.co);
        let ep_rank = lehmer_rank_5(&self.active_ep()) / 2;
        (cp_rank * 81 + co_rank) * 60 + ep_rank
    }

    /// Exact EO-preserving rank in `0..583_200`.
    /// Requires `is_eo_f2l_minus_1()` (all active pieces in 0..5, EO=0, F2L-1 solved).
    pub fn rank_eo(&self) -> u32 {
        debug_assert!(self.is_eo_f2l_minus_1());
        self.rank_eo_ignore_eo()
    }

    /// Exact full-space 5c/5e rank in `0..9_331_200` (`583_200 * 16`).
    /// Requires `is_f2l_minus_1_solved()` (active pieces in 0..5, even EO parity).
    pub fn rank_full(&self) -> u32 {
        debug_assert!(self.is_f2l_minus_1_solved());
        let eo_idx = ((self.eo[0] as u32) << 3)
            | ((self.eo[1] as u32) << 2)
            | ((self.eo[2] as u32) << 1)
            | (self.eo[3] as u32);
        self.rank_eo_ignore_eo() * 16 + eo_idx
    }

    /// Exact inverse of `rank_full` for `idx in 0..9_331_200`.
    pub fn unrank_full(idx: u32) -> Self {
        debug_assert!((idx as usize) < FULL_SPACE_SIZE);
        let eo_idx = idx & 15;
        let eo_base = idx >> 4;
        let mut s = Self::unrank_eo(eo_base);
        s.eo[0] = ((eo_idx >> 3) & 1) as u8;
        s.eo[1] = ((eo_idx >> 2) & 1) as u8;
        s.eo[2] = ((eo_idx >> 1) & 1) as u8;
        s.eo[3] = (eo_idx & 1) as u8;
        s.eo[4] = (s.eo[0] ^ s.eo[1] ^ s.eo[2] ^ s.eo[3]) & 1;
        s
    }

    /// Lossless 100-bit packing of the full 8-corner / 12-edge cube state.
    /// Layout: cp[0..8] (3b each, bits 0..24), co[0..8] (2b each, bits 24..40),
    /// ep[0..12] (4b each, bits 40..88), eo[0..12] (1b each, bits 88..100).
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

    /// Exact inverse of `pack_u128`.
    #[inline]
    pub fn unpack_u128(packed: u128) -> Self {
        let mut cp = [0u8; 8];
        let mut co = [0u8; 8];
        let mut ep = [0u8; 12];
        let mut eo = [0u8; 12];
        for i in 0..8 {
            cp[i] = ((packed >> (i * 3)) & 0b111) as u8;
        }
        for i in 0..8 {
            co[i] = ((packed >> (24 + i * 2)) & 0b11) as u8;
        }
        for i in 0..12 {
            ep[i] = ((packed >> (40 + i * 4)) & 0b1111) as u8;
        }
        for i in 0..12 {
            eo[i] = ((packed >> (88 + i)) & 0b1) as u8;
        }
        Cube5c5e { cp, co, ep, eo }
    }

    /// Exact inverse of `rank_eo` for `idx in 0..583_200`.
    pub fn unrank_eo(idx: u32) -> Self {
        debug_assert!((idx as usize) < EO_STATE_COUNT);
        let ep_half = idx % 60;
        let rem = idx / 60;
        let co_rank = rem % 81;
        let cp_rank = rem / 81;

        let cp5 = lehmer_unrank_5(cp_rank);
        let cp_par = parity_5(&cp5);

        let mut co5 = [0u8; 5];
        let mut r = co_rank;
        let mut sum = 0u8;
        for i in (0..4).rev() {
            let digit = (r % 3) as u8;
            co5[i] = digit;
            sum += digit;
            r /= 3;
        }
        co5[4] = (3 - (sum % 3)) % 3;

        let cand0 = lehmer_unrank_5(ep_half * 2);
        let ep5 = if parity_5(&cand0) == cp_par {
            cand0
        } else {
            lehmer_unrank_5(ep_half * 2 + 1)
        };

        Cube5c5e::from_active(cp5, co5, ep5, [0; 5])
    }

    /// Split corner rank in `0..9_720` (`120 * 81`) for active 5c states.
    pub fn rank_corners(&self) -> u16 {
        let cp_rank = lehmer_rank_5(&self.active_cp());
        let co_rank = encode_co_4(&self.co);
        (cp_rank * 81 + co_rank) as u16
    }

    /// Split edge rank in `0..1_920` (`120 * 16`) for active 5e states.
    pub fn rank_edges(&self) -> u16 {
        let ep_rank = lehmer_rank_5(&self.active_ep());
        let eo_rank = ((self.eo[0] as u32) << 3)
            | ((self.eo[1] as u32) << 2)
            | ((self.eo[2] as u32) << 1)
            | (self.eo[3] as u32);
        (ep_rank * 16 + eo_rank) as u16
    }
}

#[inline]
fn encode_co_4(co: &[u8; 8]) -> u32 {
    (((co[0] as u32) * 3 + co[1] as u32) * 3 + co[2] as u32) * 3 + co[3] as u32
}

#[inline]
fn lehmer_rank_5(p: &[u8; 5]) -> u32 {
    let mut rank = 0u32;
    for i in 0..5 {
        let mut smaller = 0u32;
        for j in (i + 1)..5 {
            if p[j] < p[i] {
                smaller += 1;
            }
        }
        rank += smaller * FACT_5[i];
    }
    rank
}

#[inline]
fn lehmer_unrank_5(mut rank: u32) -> [u8; 5] {
    let mut avail = [0u8, 1, 2, 3, 4];
    let mut avail_len = 5usize;
    let mut out = [0u8; 5];
    for i in 0..5 {
        let idx = (rank / FACT_5[i]) as usize;
        rank %= FACT_5[i];
        out[i] = avail[idx];
        for j in idx..(avail_len - 1) {
            avail[j] = avail[j + 1];
        }
        avail_len -= 1;
    }
    out
}

#[inline]
fn parity_5(p: &[u8; 5]) -> u8 {
    let mut inv = 0u8;
    for i in 0..5 {
        for j in (i + 1)..5 {
            if p[i] > p[j] {
                inv ^= 1;
            }
        }
    }
    inv
}

/// Forward transition lookup for single corner slot under each of the 18 moves:
/// piece sitting at `src_slot` moves to `dst_slot` with orientation delta `delta`.
pub fn corner_fwd_tables() -> &'static ([[u8; 8]; 18], [[u8; 8]; 18]) {
    static TABLES: OnceLock<([[u8; 8]; 18], [[u8; 8]; 18])> = OnceLock::new();
    TABLES.get_or_init(|| {
        let mut dst_slot = [[0u8; 8]; 18];
        let mut delta = [[0u8; 8]; 18];
        let moves = move_tables();
        for mv in Move::ALL {
            let m = &moves[mv.index()];
            for dst in 0..8 {
                let src = m.cp[dst] as usize;
                dst_slot[mv.index()][src] = dst as u8;
                delta[mv.index()][src] = m.co[dst];
            }
        }
        (dst_slot, delta)
    })
}

/// Forward transition lookup for single edge slot under each of the 18 moves:
/// piece sitting at `src_slot` moves to `dst_slot` with orientation delta `delta`.
pub fn edge_fwd_tables() -> &'static ([[u8; 12]; 18], [[u8; 12]; 18]) {
    static TABLES: OnceLock<([[u8; 12]; 18], [[u8; 12]; 18])> = OnceLock::new();
    TABLES.get_or_init(|| {
        let mut dst_slot = [[0u8; 12]; 18];
        let mut delta = [[0u8; 12]; 18];
        let moves = move_tables();
        for mv in Move::ALL {
            let m = &moves[mv.index()];
            for dst in 0..12 {
                let src = m.ep[dst] as usize;
                dst_slot[mv.index()][src] = dst as u8;
                delta[mv.index()][src] = m.eo[dst];
            }
        }
        (dst_slot, delta)
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn move_orders_and_inverses() {
        let solved = Cube5c5e::solved();
        for face_idx in 0..6 {
            let q = Move::ALL[face_idx * 3];
            let qp = Move::ALL[face_idx * 3 + 1];
            let h = Move::ALL[face_idx * 3 + 2];

            assert_eq!(q.inverse(), qp);
            assert_eq!(qp.inverse(), q);
            assert_eq!(h.inverse(), h);

            let mut s = solved;
            for _ in 0..4 {
                s = s.apply_move(q);
            }
            assert_eq!(s, solved, "face {} order != 4", q.as_str());

            assert_eq!(solved.apply_move(h).apply_move(h), solved);
            assert_eq!(solved.apply_move(q).apply_move(qp), solved);
            assert_eq!(solved.apply_move(q).apply_move(q), solved.apply_move(h));
        }
    }

    #[test]
    fn sexy_move_order_6() {
        let solved = Cube5c5e::solved();
        let mut s = solved;
        for _ in 0..6 {
            s = s.apply_alg("R U R' U'").unwrap();
        }
        assert_eq!(s, solved);
    }

    #[test]
    fn compose_and_inverse_match_apply() {
        let a = Cube5c5e::solved().apply_alg("R U R' U' F R' F' R").unwrap();
        let b = Cube5c5e::solved().apply_alg("D R2 U' L B2").unwrap();
        let seq = a.apply_alg("D R2 U' L B2").unwrap();
        assert_eq!(a.compose(&b), seq);
        assert_eq!(a.compose(&a.inverse()), Cube5c5e::solved());
        assert_eq!(a.inverse().compose(&a), Cube5c5e::solved());
    }

    #[test]
    fn rank_unrank_eo_round_trip_over_1000_states() {
        let mut indices: Vec<u32> = (0..EO_STATE_COUNT as u32).step_by(500).collect();
        indices.push(0);
        indices.push(1);
        indices.push(59);
        indices.push(60);
        indices.push((EO_STATE_COUNT - 1) as u32);
        assert!(indices.len() > 1000);

        for idx in indices {
            let s = Cube5c5e::unrank_eo(idx);
            assert!(s.is_eo_f2l_minus_1(), "idx={} not EO+F2L-1", idx);
            let r = s.rank_eo();
            assert_eq!(r, idx, "round-trip mismatch at idx={}", idx);
            assert!((s.rank_corners() as usize) < CORNER_RANK_COUNT);
            assert!((s.rank_edges() as usize) < EDGE_RANK_COUNT);
        }
    }

    #[test]
    fn rank_eo_matches_reachable_eo_states() {
        let mut s = Cube5c5e::solved();
        let algs = [
            "R U R' U R U2 R'",
            "R2 U R U R' U' R' U' R' U R'",
            "R' D' R U R' D R U'",
            "R' U L' U2 R U' R' U2 R L",
        ];
        for alg in algs {
            s = s.apply_alg(alg).unwrap();
            assert!(s.is_eo_f2l_minus_1());
            let r = s.rank_eo();
            assert!((r as usize) < EO_STATE_COUNT);
            assert_eq!(Cube5c5e::unrank_eo(r), s);
        }
    }

    #[test]
    fn split_ranks_bounds_with_non_eo() {
        let s = Cube5c5e::solved()
            .apply_alg("F R U R' U' F'")
            .unwrap();
        assert!(!s.is_eo_f2l_minus_1());
        assert!((s.rank_corners() as usize) < CORNER_RANK_COUNT);
        assert!((s.rank_edges() as usize) < EDGE_RANK_COUNT);
    }

    #[test]
    fn rank_unrank_full_round_trip_over_2000_states() {
        let mut indices: Vec<u32> = (0..FULL_SPACE_SIZE as u32).step_by(4099).collect();
        for &edge_case in &[0u32, 1, 15, 16, 17, 959, 960, (FULL_SPACE_SIZE - 1) as u32] {
            indices.push(edge_case);
        }
        assert!(indices.len() > 2000);

        for idx in indices {
            let s = Cube5c5e::unrank_full(idx);
            assert!(s.is_f2l_minus_1_solved(), "idx={} not F2L-1 solved", idx);
            let eo_parity = (s.eo[0] ^ s.eo[1] ^ s.eo[2] ^ s.eo[3] ^ s.eo[4]) & 1;
            assert_eq!(eo_parity, 0, "idx={} odd EO parity", idx);
            assert_eq!(s.rank_full(), idx, "round-trip mismatch at idx={}", idx);
        }
    }

    #[test]
    fn rank_full_matches_reachable_non_eo_states() {
        let base_algs = [
            "F R U R' U' F'",
            "F U R U' R' F'",
            "R U R' U' R' F R F'",
            "F R U' R' U' R U R' F'",
            "R U R' U R U2 R'",
            "R' D' R U R' D R U'",
            "U",
            "U'",
            "U2",
        ];
        let mut visited: std::collections::HashSet<u32> = std::collections::HashSet::new();
        let mut frontier: Vec<Cube5c5e> = vec![Cube5c5e::solved()];
        let mut non_eo_count = 0usize;

        while let Some(cur) = frontier.pop() {
            if visited.len() >= 2500 {
                break;
            }
            for alg in &base_algs {
                let next = cur.apply_alg(alg).unwrap();
                assert!(next.is_f2l_minus_1_solved(), "alg {} broke F2L-1", alg);
                let r = next.rank_full();
                assert!((r as usize) < FULL_SPACE_SIZE);
                assert_eq!(Cube5c5e::unrank_full(r), next);
                if visited.insert(r) {
                    if !next.is_eo_f2l_minus_1() {
                        non_eo_count += 1;
                    }
                    frontier.push(next);
                }
            }
        }
        assert!(visited.len() >= 2000, "only reached {} states", visited.len());
        assert!(non_eo_count >= 1000, "only reached {} non-EO states", non_eo_count);
    }

    #[test]
    fn pack_unpack_u128_round_trip_full_cube() {
        let solved = Cube5c5e::solved();
        assert_eq!(Cube5c5e::unpack_u128(solved.pack_u128()), solved);
        assert_ne!(solved.pack_u128(), u128::MAX);

        let scrambles = [
            "R",
            "D",
            "F",
            "L",
            "B",
            "R U D' F2 L' B R2 U' F",
            "F' R2 D B2 L U' R F D2",
            "D2 L' B R' F U2 D' R B'",
        ];
        for sc in &scrambles {
            let s = solved.apply_alg(sc).unwrap();
            let p = s.pack_u128();
            assert_eq!(p >> 100, 0, "top 28 bits must be zero");
            assert_eq!(Cube5c5e::unpack_u128(p), s, "round-trip failed for {}", sc);
        }
    }
}
