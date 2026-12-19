# How the Discovered ZZ Finish Works (Speedcuber Guide)

If you already solve with **ZZ** (or CFOP with edge control) and want a **2-look Last Slot + Last Layer (LSLL)** finish without learning 493 ZBLLs, this guide explains the best method our evolutionary solver discovered—in plain cubing terms.

> **TL;DR:** Instead of doing **ZZ-CT** (orient corners first, then deal with awkward TTLL D-moves), solve your **last F2L slot + Corner Permutation (CP)** in Step 1 (**116 algs**), then finish the whole cube with **2GLL** in Step 2 (**84 algs**). That's **200 algs total** (just 3 more than ZZ-CT), faster fingertricks, the same recognition difficulty, and a slightly higher last-layer skip rate (**1 in 324**).

---

## The 2-Step Overview

You start from the normal ZZ position: **EO is done** and **F2L-1 is solved** (only the front-right slot + top layer are left, and all top edges are already oriented).

| Start (ZZ F2L-1) | After Step 1: LS-CP (`116` algs) | After Step 2: 2GLL (`84` algs) |
| :---: | :---: | :---: |
| ![ZZ F2L-1](https://visualcube.api.cubing.net/visualcube.php?fmt=svg&bg=t&size=165&fd=tutuuututttttrrtrrtttfftfftddtddddddtttlllllltttbbbbbb) | ![After LS-CP](https://visualcube.api.cubing.net/visualcube.php?fmt=svg&bg=t&size=165&fd=tutuuututrtrrrrrrrftfffffffdddddddddltlllllllbtbbbbbbb) | ![Solved Cube](https://visualcube.api.cubing.net/visualcube.php?fmt=svg&bg=t&size=165&fd=uuuuuuuuurrrrrrrrrfffffffffdddddddddlllllllllbbbbbbbbb) |
| All edges oriented, front-right slot + U layer unsolved | Front-right slot is solved **and** all 4 top corners are in the right order (ignore twists!) | Whole cube solved in 1 look with mostly `<R, U>` 2-gen algs! |

### Step 1: Last Slot + Corner Permutation (`116` algs)
- **Goal:** Solve the front-right F2L pair (`FR` edge + `DFR` corner) while putting the 4 top corners into the right relative order (solved CP—no diagonal or adjacent corner swap left).
- **What you ignore:** You **don't** care which way the top corners are twisted yet, and you don't care where the 4 top edges are.
- **Feel:** Uses `<R, U, F, L>` algs—short, intuitive triggers (similar length to TSLE, averaging ~9.9 fingertrick cost).

### Step 2: 2GLL (`84` algs)
- **Goal:** Solve the rest of the cube in one algorithm!
- **Why it's fast:** Because all edges are already oriented *and* all corners are already permuted, every case is a **2GLL** (2-Generator Last Layer). Almost every alg is pure `<R, U>` spam, with a few `D`/`F` shortcuts on the longest cases—averaging **0.82 MCC faster than TTLL**.
- **Bonus:** You get a true **Last Layer skip 1 in 324 solves (~0.31%)**, slightly better than ZZ-CT's 1 in 360 (~0.28%).

---

## How It Compares to Methods You Already Know

| Method | Total Algs | Step 1 | Step 2 | Why Cubers Like / Dislike It |
| :--- | ---: | :--- | :--- | :--- |
| **F2L + OCLL + PLL** (3-look) | **28** | Intuitive F2L | OCLL (7) + PLL (21) | Easiest to learn, but takes 3 looks instead of 2. |
| **Vanilla ZZ-CT** | 197 | TSLE (104) | TTLL + PLL (93) | Nice 2-gen Step 1, but TTLL has lots of awkward `<R, U, D>` algs. |
| **Twisted ZZ-CT** | 197 | Twisted TSLE (104) | Twisted TTLL + PLL (93) | Better TTLL algs, but you have to mentally twist `DFR` during recognition. |
| **LS-CP + 2GLL** *(our #1 <=220)* | **200** | LS-CP (116) | **2GLL (84)** | **Only +3 algs over ZZ-CT**, way nicer `<R, U>` last layer, higher LL skip rate. |
| **Twisted-DFR 2GLL** *(bonus pro variant)* | 292 | Twisted LS-CP (**38**) | 5-Corner 2GLL (254) | Tiny 38-alg Step 1 and **1+ full MCC faster than ZZ-CT**, still 200 algs smaller than ZBLL! |
| **F2L + ZBLL** | 493 | Intuitive F2L | ZBLL (493) | Fastest 1-look LL, huge alg count to memorize. |

---

## Bonus Variant: Twisted-DFR 2GLL (`292` algs)

Our solver also stumbled onto a really cool intermediate method between ZZ-CT (`197` algs) and ZBLL (`493` algs):

| Start (ZZ F2L-1) | After Step 1: Twisted LS-CP (**only 38 algs!**) | After Step 2: 5-Corner 2GLL (`254` algs) |
| :---: | :---: | :---: |
| ![ZZ F2L-1](https://visualcube.api.cubing.net/visualcube.php?fmt=svg&bg=t&size=165&fd=tutuuututttttrrtrrtttfftfftddtddddddtttlllllltttbbbbbb) | ![After Twisted LS-CP](https://visualcube.api.cubing.net/visualcube.php?fmt=svg&bg=t&size=165&fd=tutuuututrtrrrrtrrftfffffftddtddddddltlllllllbtbbbbbbb) | ![Solved Cube](https://visualcube.api.cubing.net/visualcube.php?fmt=svg&bg=t&size=165&fd=uuuuuuuuurrrrrrrrrfffffffffdddddddddlllllllllbbbbbbbbb) |
| Normal ZZ F2L-1 | `FR` edge is solved, `DFR` is in its slot **but can be twisted**, and top CP is solved | Untwists `DFR` + finishes the top layer in one look—still faster than TTLL! |

Because you don't have to orient `DFR` in Step 1, Step 1 shrinks from 116 algs down to **just 38 super-fast algs** (averaging `8.67` MCC!). Step 2 grows to 254 algs, bringing total execution down to **`23.64` MCC**—over a full point faster than Vanilla ZZ-CT (`24.68`).

---

## Example Algorithms (Click to Watch in 3D)

These are real algorithms solved by our 3x3 solver—click **Watch in 3D** on any row to see it animate on `alg.cubing.net`:

| Step | Case | Algorithm | Length | 3D Replay | What It Does |
| :--- | :---: | :--- | ---: | :---: | :--- |
| **LS-CP (200-alg) Step 1** | ![LS-CP (200-alg) Step 1](https://visualcube.api.cubing.net/visualcube.php?fmt=svg&bg=t&size=135&case=R2+U+R+U+R%27+U%27+R%27+U%27+R%27+U+R2+U%27+R+U%27+R%27+U+R+U%27+R%27+U2+R) | `R2 U R U R' U' R' U' R' U R2 U' R U' R' U R U' R' U2 R` | 21 moves | [Watch in 3D](https://alg.cubing.net/?alg=R2+U+R+U+R%27+U%27+R%27+U%27+R%27+U+R2+U%27+R+U%27+R%27+U+R+U%27+R%27+U2+R&type=alg) | Solves last slot + U corner permutation |
| **2GLL (200-alg) Step 2** | ![2GLL (200-alg) Step 2](https://visualcube.api.cubing.net/visualcube.php?fmt=svg&bg=t&size=135&case=R2+U+R+U+R%27+U%27+R%27+U%27+R%27+U+R2+U%27+R+U%27+R%27+U+R+U%27+R%27+U2+R) | `R2 U R U R' U' R' U' R' U R2 U' R U' R' U R U' R' U2 R` | 21 moves | [Watch in 3D](https://alg.cubing.net/?alg=R2+U+R+U+R%27+U%27+R%27+U%27+R%27+U+R2+U%27+R+U%27+R%27+U+R+U%27+R%27+U2+R&type=alg) | Finishes the cube from solved CP |
| **Twisted LS-CP (292-alg) Step 1** | ![Twisted LS-CP (292-alg) Step 1](https://visualcube.api.cubing.net/visualcube.php?fmt=svg&bg=t&size=135&case=R2+U+R+U+R%27+U%27+R%27+U%27+R%27+U+R2+U%27+R+U%27+R%27+U+R+U%27+R%27+U2+R) | `R2 U R U R' U' R' U' R' U R2 U' R U' R' U R U' R' U2 R` | 21 moves | [Watch in 3D](https://alg.cubing.net/?alg=R2+U+R+U+R%27+U%27+R%27+U%27+R%27+U+R2+U%27+R+U%27+R%27+U+R+U%27+R%27+U2+R&type=alg) | Solves FR + places DFR (ignoring twist) + U CP |
| **5-Corner 2GLL (292-alg) Step 2** | ![5-Corner 2GLL (292-alg) Step 2](https://visualcube.api.cubing.net/visualcube.php?fmt=svg&bg=t&size=135&case=R2+U+R+U+R%27+U%27+R%27+U%27+R%27+U+R2+U%27+R+U%27+R%27+U+R+U%27+R%27+U2+R) | `R2 U R U R' U' R' U' R' U R2 U' R U' R' U R U' R' U2 R` | 21 moves | [Watch in 3D](https://alg.cubing.net/?alg=R2+U+R+U+R%27+U%27+R%27+U%27+R%27+U+R2+U%27+R+U%27+R%27+U+R+U%27+R%27+U2+R&type=alg) | Untwists DFR + solves entire last layer |

---

## Want the Full Math & Benchmarks?

Check out **[RESULTS.md](RESULTS.md)** for the full evolutionary search benchmarks (`E[MCC]`, recognition scores, and worst-case bottleneck analysis) across all 7 milestones.
