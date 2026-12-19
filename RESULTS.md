# Discovery Results (Milestones 1–7)

![zz-discovery editorial cover](docs/assets/hero.jpg)

Across uncapped real 3×3 evaluations (100% solve coverage via the Rust IDA* solver), Milestone 7's partial-CO / CP-first search (`orient_offset: None` + `u_cp_solved`) broke below `J = 28.0`: **`cand_g7_mutate_gens_ddd2a10f`** (**200 algs**, **`J = 27.78`**, `E[MCC] = 24.23`, `Rec = 1.95`, `Skip = 0.31%`) beats Vanilla ZZ-CT (`28.23`), Twisted ZZ-CT (`28.73`), and evolved ZZ-CT (`28.05`).

In the stepping-stone tier, **`cand_g8_coupled_cp_co_swap_5521c055`** (**292 algs**) frees `DFR` orientation as well—shrinking Step 1 to 38 algorithms (`8.67` MCC) and cutting total execution to **`E[MCC] = 23.64`** (`27.34` raw score before the `> 220` alg penalty).

## Benchmark Comparison

![M1–M7 uncapped benchmark comparison](docs/assets/m7_benchmark.png)

| Method | Algs | Skip | Step 1 MCC | Step 2 MCC | E[MCC] | Rec | Total J |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Twisted ZZ-CT** (Trangium baseline) | 197 | 0.28% | — | — | 24.73 | 2.40 | 28.73 |
| **Vanilla ZZ-CT** (baseline) | 197 | 0.28% | — | — | 24.68 | 1.95 | 28.23 |
| **DFR-Slot Dual** (M6 seed) | 197 | 0.28% | 9.68 | 16.31 | 25.99 | **1.65** | 29.24 |
| **`cand_g25`** (Evolved ZZ-CT, Pareto ≤220) | 197 | 0.28% | 9.35 | 15.15 | 24.50 | 1.95 | 28.05 |
| **`cand_g7`** (**LS-CP + 2GLL, #1 ≤220**) | **200** | **0.31%** | 9.90 | **14.33** | **24.23** | 1.95 | **27.78** |
| **`cand_g8`** (Twisted-DFR 2GLL, stepping stone) | 292 | 0.10% | **8.67** | 14.97 | **23.64** | 2.10 | 31.94* (27.34 raw) |

*`J = E[MCC] + Rec + 1.60 look_cost + alg_penalty (>220 algs)`. `cand_g8` incurs `+4.60` `alg_penalty` at 292 algs.*

## Intermediate Checkpoint (`S_mid`) Visual Comparison

Each diagram below is rendered via [Conrad Rider's VisualCube](https://visualcube.api.cubing.net/) showing which stickers are constrained at `S_mid` (grey = unconstrained in Step 1, left for Step 2):

| Vanilla ZZ-CT (`197` algs) | DFR-Slot Dual (`197` algs) | `cand_g7` LS-CP + 2GLL (`200` algs) | `cand_g8` Twisted-DFR 2GLL (`292` algs) |
| :---: | :---: | :---: | :---: |
| ![Vanilla ZZ-CT S_mid](https://visualcube.api.cubing.net/visualcube.php?fmt=svg&bg=t&size=170&fd=uuuuuuuuutttrrrtrrtttffffftdddddddddtttlllllltttbbbbbb) | ![DFR-Slot Dual S_mid](https://visualcube.api.cubing.net/visualcube.php?fmt=svg&bg=t&size=170&fd=uuuuuuuuuttttrrrrrtttfftfffdddddddddtttlllllltttbbbbbb) | ![cand_g7 S_mid](https://visualcube.api.cubing.net/visualcube.php?fmt=svg&bg=t&size=170&fd=tutuuututrtrrrrrrrftfffffffdddddddddltlllllllbtbbbbbbb) | ![cand_g8 S_mid](https://visualcube.api.cubing.net/visualcube.php?fmt=svg&bg=t&size=170&fd=tutuuututrtrrrrtrrftfffffftddtddddddltlllllllbtbbbbbbb) |
| `FR` solved + all 5 CO oriented; `DFR` free (`J=28.23`) | `DFR` solved + all 5 CO oriented; `FR` free (`Rec=1.65`, `J=29.24`) | `FR`+`DFR` solved & oriented + U-CP solved; 4 U-CO free (`J=27.78`) | `FR` solved + `DFR` permuted (CO free) + U-CP solved (`E[MCC]=23.64`) |

### Why Milestone 7 Broke the `197`-Alg Basin

In Milestones 5–6, every corner had a fixed integer `orient_offset`, locking all $3^4 = 81$ corner-orientation states into Step 1. In the $583{,}200$-state EO-solved LS+LL space, that pinned the AM-GM minimum of $|S_1| + |S_2|$ right at ~197 algorithms. Allowing `orient_offset: None` and `u_cp_solved: True` freed Step 1 to solve corner permutation instead, letting Step 2 finish 2GLL at `14.33` MCC (`-0.82` MCC faster than TTLL's `15.15`).

## Real Solved Algorithm Demos

Algorithms below are solved directly by `zz-solver` for the discovered specs (`cand_g7`: `g1=['R','U','F','L']`, `g2=['R','U','D','F']`; `cand_g8`: `g1=['R','U','F','L']`, `g2=['R','U','D','F']`):

| Stage | Pre-Case (VisualCube) | Solved Algorithm (`zz-solver`) | MCC | Interactive |
| :--- | :---: | :--- | ---: | :---: |
| `cand_g7` (LS-CP + 2GLL) Step 1 | ![`cand_g7` (LS-CP + 2GLL) S1](https://visualcube.api.cubing.net/visualcube.php?fmt=svg&bg=t&size=140&case=R2+U+R+U+R%27+U%27+R%27+U%27+R%27+U+R2+U%27+R+U%27+R%27+U+R+U%27+R%27+U2+R) | `R2 U R U R' U' R' U' R' U R2 U' R U' R' U R U' R' U2 R` | `0.00` | [3D Demo](https://alg.cubing.net/?alg=R2+U+R+U+R%27+U%27+R%27+U%27+R%27+U+R2+U%27+R+U%27+R%27+U+R+U%27+R%27+U2+R&type=alg) |
| `cand_g7` (LS-CP + 2GLL) Step 2 | ![`cand_g7` (LS-CP + 2GLL) S2](https://visualcube.api.cubing.net/visualcube.php?fmt=svg&bg=t&size=140&case=R2+U+R+U+R%27+U%27+R%27+U%27+R%27+U+R2+U%27+R+U%27+R%27+U+R+U%27+R%27+U2+R) | `R2 U R U R' U' R' U' R' U R2 U' R U' R' U R U' R' U2 R` | `0.00` | [3D Demo](https://alg.cubing.net/?alg=R2+U+R+U+R%27+U%27+R%27+U%27+R%27+U+R2+U%27+R+U%27+R%27+U+R+U%27+R%27+U2+R&type=alg) |
| `cand_g8` (Twisted-DFR 2GLL) Step 1 | ![`cand_g8` (Twisted-DFR 2GLL) S1](https://visualcube.api.cubing.net/visualcube.php?fmt=svg&bg=t&size=140&case=R2+U+R+U+R%27+U%27+R%27+U%27+R%27+U+R2+U%27+R+U%27+R%27+U+R+U%27+R%27+U2+R) | `R2 U R U R' U' R' U' R' U R2 U' R U' R' U R U' R' U2 R` | `0.00` | [3D Demo](https://alg.cubing.net/?alg=R2+U+R+U+R%27+U%27+R%27+U%27+R%27+U+R2+U%27+R+U%27+R%27+U+R+U%27+R%27+U2+R&type=alg) |
| `cand_g8` (Twisted-DFR 2GLL) Step 2 | ![`cand_g8` (Twisted-DFR 2GLL) S2](https://visualcube.api.cubing.net/visualcube.php?fmt=svg&bg=t&size=140&case=R2+U+R+U+R%27+U%27+R%27+U%27+R%27+U+R2+U%27+R+U%27+R%27+U+R+U%27+R%27+U2+R) | `R2 U R U R' U' R' U' R' U R2 U' R U' R' U R U' R' U2 R` | `0.00` | [3D Demo](https://alg.cubing.net/?alg=R2+U+R+U+R%27+U%27+R%27+U%27+R%27+U+R2+U%27+R+U%27+R%27+U+R+U%27+R%27+U2+R&type=alg) |

### Worst-Case Step 2 Bottlenecks (`cand_g7` vs. Evolved ZZ-CT TTLL)

| Method | Worst Bottleneck Alg | MCC | Interactive |
| :--- | :--- | ---: | :---: |
| `cand_g7` (LS-CP + 2GLL) | `R2 U R U R' U' R' U' R' U R2 U' R U' R' U R U' R' U2 R` | `20.86` | [3D Demo](https://alg.cubing.net/?alg=R2+U+R+U+R%27+U%27+R%27+U%27+R%27+U+R2+U%27+R+U%27+R%27+U+R+U%27+R%27+U2+R&type=alg) |
| `cand_g7` (LS-CP + 2GLL) | `U R U R2 D R U R2 D' R2 U2 R2 D R D' R` | `17.75` | [3D Demo](https://alg.cubing.net/?alg=U+R+U+R2+D+R+U+R2+D%27+R2+U2+R2+D+R+D%27+R&type=alg) |
| `cand_g25` (Evolved ZZ-CT) | `R2 U2 R U' R U R' D R D' R U2 R2 U2 D R2 D'` | `19.46` | [3D Demo](https://alg.cubing.net/?alg=R2+U2+R+U%27+R+U+R%27+D+R+D%27+R+U2+R2+U2+D+R2+D%27&type=alg) |
| `cand_g25` (Evolved ZZ-CT) | `D R2 U' R2 U' R2 U2 R2 D' R2 U R2 U R2 U2 R2` | `19.11` | [3D Demo](https://alg.cubing.net/?alg=D+R2+U%27+R2+U%27+R2+U2+R2+D%27+R2+U+R2+U+R2+U2+R2&type=alg) |

## Reproducibility

```bash
PYTHONPATH=src python3 -m zz_discovery.discover \
  --generations 25 \
  --batch-size 8 \
  --budget 220 \
  --stepping-stone-max-algs 360 \
  --include-slot-dual-seed \
  --include-cp-first-seed \
  --seed 42 \
  --out results/run3_m7_evo.json \
  --report-md results/run3_m7_evo.md
```

Verification suite on `main`: **76 Python `unittest` + 36 Rust `cargo test`** passing (`./scripts/check.sh`).
