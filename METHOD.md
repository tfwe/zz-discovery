# How the Discovered ZZ Finish Works (Speedcuber Guide)

If you already solve with **ZZ** (or CFOP with edge control) and want to see what our evolutionary solver found in the **≤ 220-alg 2-look Last Slot + Last Layer (LSLL)** space, this guide explains the top discovered finish in plain cubing terms.

> **TL;DR & Prior Art:** Without being given CPLS as a human alg sheet, the evolutionary solver independently rediscovered **LS-CP + 2GLL**—known in the SpeedSolving community as **CPLS + 2GLL (ZZ-d)** (originally proposed by Baian Liu in 2009, with **ZZ-e / ZZ-Orbit** as its paired-F2L subset). You solve your **last F2L slot + Corner Permutation (CP)** in Step 1 (**116 algs**), then finish with **2GLL** in Step 2 (**84 algs**). That's **200 algs total** (+3 over ZZ-CT) with cleaner `<R, U>` last-layer fingertricks (`-0.45` MCC in our model, `< 1%` of a full solve) and a slightly higher LL skip rate (**1 in 324**), **at the trade-off of harder Step 1 CP-through-CO recognition**.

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
| **Twisted ZZ-CT (wide `r`)** | 197 | Twisted TSLE (104) | Twisted TTLL + PLL (93) | Beats Vanilla ZZ-CT on both steps once wide `r` triggers are allowed (0 fallbacks, max 15 moves), at the cost of mentally twisting `DFR`. |
| **LS-CP + 2GLL** *(rediscovered CPLS / ZZ-d)* | **200** | LS-CP / CPLS (116) | **2GLL (84)** | +3 algs over ZZ-CT and cleaner `<R, U>` last layer, trading for harder Step 1 CP recognition. |
| **Corner Phasing + Reduced ZBLL** *(M8 variant)* | 283 | Last Slot + Diagonal Corner Separation | No-Adjacent-Swap ZBLL | Keeps opposite corners diagonal during Last Slot—easier recognition than CPLS and cuts out all adjacent-swap ZBLLs. |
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
| **LS-CP (200-alg) Step 1** | ![LS-CP (200-alg) Step 1](https://visualcube.api.cubing.net/visualcube.php?fmt=svg&bg=t&size=135&case=U2+F+U+F%27+R+F+U%27+F%27+R%27) | `U2 F U F' R F U' F' R'` | 9 moves | [Watch in 3D](https://alg.cubing.net/?alg=U2+F+U+F%27+R+F+U%27+F%27+R%27&type=alg) | Solves last slot + U corner permutation |
| **2GLL (200-alg) Step 2** | ![2GLL (200-alg) Step 2](https://visualcube.api.cubing.net/visualcube.php?fmt=svg&bg=t&size=135&case=R%27+U%27+R+U+R2+U%27+R+U%27+R%27+U2+R2+U+R%27+U%27+R) | `R' U' R U R2 U' R U' R' U2 R2 U R' U' R` | 15 moves | [Watch in 3D](https://alg.cubing.net/?alg=R%27+U%27+R+U+R2+U%27+R+U%27+R%27+U2+R2+U+R%27+U%27+R&type=alg) | Finishes the cube from solved CP |
| **Twisted LS-CP (292-alg) Step 1** | ![Twisted LS-CP (292-alg) Step 1](https://visualcube.api.cubing.net/visualcube.php?fmt=svg&bg=t&size=135&case=U2+F+R+U+R%27+U%27+R%27+F%27+R) | `U2 F R U R' U' R' F' R` | 9 moves | [Watch in 3D](https://alg.cubing.net/?alg=U2+F+R+U+R%27+U%27+R%27+F%27+R&type=alg) | Solves FR + places DFR (ignoring twist) + U CP |
| **5-Corner 2GLL (292-alg) Step 2** | ![5-Corner 2GLL (292-alg) Step 2](https://visualcube.api.cubing.net/visualcube.php?fmt=svg&bg=t&size=135&case=U2+F+R+U+R2+F2+D%27+F%27+D+F%27+R+U%27+F%27) | `U2 F R U R2 F2 D' F' D F' R U' F'` | 13 moves | [Watch in 3D](https://alg.cubing.net/?alg=U2+F+R+U+R2+F2+D%27+F%27+D+F%27+R+U%27+F%27&type=alg) | Untwists DFR + solves entire last layer |
| **Twisted TTLL (wide `r`)** | ![Twisted TTLL wide r 1](https://visualcube.api.cubing.net/visualcube.php?fmt=svg&bg=t&size=135&case=U2+F+R%27+D2+r+D%27+r%27+D2+R2+F%27+R%27) | `U2 F R' D2 r D' r' D2 R2 F' R'` | 11 moves | [Watch in 3D](https://alg.cubing.net/?alg=U2+F+R%27+D2+r+D%27+r%27+D2+R2+F%27+R%27&type=alg) | Wide-`r` Twisted TTLL trigger |
| **Twisted TTLL (wide `r`)** | ![Twisted TTLL wide r 2](https://visualcube.api.cubing.net/visualcube.php?fmt=svg&bg=t&size=135&case=R%27+U+F%27+r%27+F%27+r+F2+R%27+F%27+R2) | `R' U F' r' F' r F2 R' F' R2` | 10 moves | [Watch in 3D](https://alg.cubing.net/?alg=R%27+U+F%27+r%27+F%27+r+F2+R%27+F%27+R2&type=alg) | Short wide-`r` Twisted TTLL finish |

---

## Want the Full Math & Benchmarks?

Check out **[RESULTS.md](RESULTS.md)** for the full evolutionary search benchmarks (`E[MCC]`, recognition scores, and worst-case bottleneck analysis) across all 7 milestones.
