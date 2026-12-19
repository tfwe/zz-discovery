# zz-discovery

Exact 3x3 Rust solver + MAP-Elites exploration infrastructure for systematically searching 2-look Last Slot + Last Layer (LSLL) cubing methods from EO + F2L-1 (FR open) to Solved.

## Architecture

- **State Spec (`S_mid`):** Declarative JSON mask over the 5 active corners (`UFR, UFL, UBL, UBR, DFR`) and 5 active edges (`UF, UL, UB, UR, FR`).
- **Case Enumerator & Solver:** Symmetry-reduced enumeration and top-k alg generation over EO-preserving and non-EO move sets.
- **Evaluator:** Probability-weighted Move Count Cost (MCC), 2-sided `{U, F, R}` recognition scoring, and alg-budget penalties calibrated against Vanilla ZZ-CT, Twisted ZZ-CT, WV/OCLL+PLL, and ZBLL.
- **Outer Loop:** MAP-Elites Pareto archive over alg count and skip rate.

## Milestone 1: Scoring & Baseline Calibration

### Modules (`src/zz_discovery/`)

- `spec.py`: Declarative intermediate state (`IntermediateStateSpec`) and method (`MethodSpec`) schemas over the 5 active corners and 5 active edges.
- `mcc.py`: Move-count and fingertrick execution model (`MCCWeights`, `score_alg_mcc`, `expected_mcc`).
- `recognition.py`: 5c5e cube state simulator (`Cube5c5e`) and 2-sided `{U, F, R}` recognition scoring (`score_recognition`).
- `evaluator.py`: Combined method evaluator (`EvaluatorConfig`, `StepInput`, `EvaluationReport`, `evaluate_method`) integrating `E[MCC]`, look cost, recognition cost, and alg-budget penalty.
- `baselines.py`: Calibration suite (`run_baselines`, `verify_baseline_ordering`) and CLI report.

### Running the Baseline Calibration CLI

```bash
PYTHONPATH=src python3 -m zz_discovery.baselines
```

### Baseline Families & Ordering Invariants

The calibration suite models 4 baseline families across 5 configurations:
1. **Vanilla ZZ-CT** (`TSLE` + `TTLL`, 197 algs, 2 looks)
2. **Twisted ZZ-CT** (`Twisted TSLE` + `Twisted TTLL`, 197 algs, 2 looks)
3. **Insert + OCLL + PLL** (28 algs, 3 looks) / **WV + PLL** (48 algs, 2 looks)
4. **ZZ-A (Insert + ZBLL)** (493 algs, 2 looks)

`verify_baseline_ordering()` checks 3 Milestone 1 proxy-pool calibration invariants (over hand-picked 16–18 alg pools in `baselines.py`):
1. `Twisted ZZ-CT` has strictly lower total cost than `Vanilla ZZ-CT` at `alg_budget=200`.
2. `ZZ-A (Insert + ZBLL)` has strictly lower total cost than `Insert + OCLL + PLL` when alg penalty is disabled (`lambda_alg=0.0`).
3. On the `(n_algs, total_cost)` Pareto frontier at `alg_budget=200`, `Twisted ZZ-CT` is non-dominated, at least one low-alg baseline (`Insert + OCLL + PLL` or `WV + PLL`) is non-dominated, and `Twisted ZZ-CT` strictly dominates `Vanilla ZZ-CT`.

> **Proxy vs. Exact 3x3 Solver Note:** Under M5–M7's uncapped outer-face `<R, U, D, F>` 3x3 solver, Twisted ZZ-CT scores `J = 28.73` (`E[MCC] = 24.73`, `Rec = 2.40`) vs. Vanilla ZZ-CT's `J = 28.23` (`E[MCC] = 24.68`, `Rec = 1.95`). Two modeling gaps explain this: (1) human Twisted TTLL+ benefits from wide `<r, u, f>` / `<R, U, L>` triggers outside `<R, U, D, F>`, so the outer-face solver falls back to 25-move (`24.71` MCC) 2-phase solutions on the hardest Step 2 cases (`13.94` vs. `12.50` HTM), and (2) Step 1 incurs `+0.45` `w_offset` for virtual DFR twisting.

## Milestone 2: Rust 5c/5e Enumerator & Solver

### Building the Solver

The Rust crate lives at the repository root (`Cargo.toml`, `rust/src/`) with `serde` and `serde_json` as its only dependencies, exposing exact full-space 5c/5e ranking (`FULL_SPACE_SIZE = 9_331_200`, `rank_full` / `unrank_full`) and lossless 100-bit `u128` state packing (`pack_u128` / `unpack_u128`):

```bash
cargo build --release
```

### `zz-solver` CLI Modes (JSON over stdio)

- `apply`: applies an HTM algorithm string and returns the resulting 5c/5e state (`cp`, `co`, `ep`, `eo`).
  ```bash
  echo '{"alg": "R U R''' U'''"}' | ./target/release/zz-solver apply
  ```
- `enumerate`: enumerates symmetry-reduced Step 1 / Step 2 case counts, skip rates, and early budget pruning (`pruned`) for an `IntermediateStateSpec` JSON payload.
  ```bash
  ./target/release/zz-solver enumerate < req.json
  ```
- `solve`: enumerates and runs the hybrid deterministic top-k solver: fast Bidirectional Meet-in-the-Middle IDA* (`Corner5Table`/`Corner4Table` + `Edge5PermTable`/`Edge4EoTable` PDBs and lossless `u128` backward horizon table) paired with a flat `583_200`-byte (EO) / `9_331_200`-byte (9.3 MB full-space non-EO via `rank_full`/`unrank_full`) multi-source trigger BFS with HTM move cancellation, achieving `100%` `<R, U, D>` and `<R, U, D, F>` coverage with every returned algorithm independently verified.
  ```bash
  ./target/release/zz-solver solve < req.json
  ```

### Python Bridge (`zz_discovery.solver_bridge`)

```python
from zz_discovery import SolverBridge, find_solver_binary

bridge = SolverBridge()  # honors ZZ_SOLVER_BIN, then target/release, then target/debug
state = bridge.apply_alg("R U R' U R U2 R'")
summary = bridge.enumerate_spec(spec, hard_alg_budget=220)
report = bridge.solve_and_evaluate(method_spec, hard_alg_budget=220, top_k=3)
```

## Milestone 3: MAP-Elites Discovery Loop

### Modules (`src/zz_discovery/`)

- `archive.py`: 2D MAP-Elites archive (`ArchiveConfig`, `ArchiveEntry`, `MapElitesArchive`) over `(n_algs, skip_rate)` with strict solve-coverage rejection, Pareto frontier computation, JSON checkpoint/resume, and Markdown table rendering.
- `mutator.py`: `EvolutionaryMutator` (6 valid cubing operators: `twist_corner_offset`, `flip_edge_offset`, `toggle_piece_perm`, `mutate_gens`, `mutate_piece_separation`, `mutate_adjust`) and `LLMBottleneckMutator` (OpenAI-compatible stdlib `urllib.request` client with graceful evolutionary fallback).
- `solver_bridge.py`: Adds `canonical_spec_hash`, `SolveEvaluationResult`, in-memory enum/solve caching, and `SolverBridge.evaluate_candidate()` with fail-closed `min_required_coverage` guarding.
- `discover.py`: Full-coverage `<R, U, D, F>` seed builders (`seed_vanilla_zz_ct`, `seed_twisted_zz_ct`, and corner-first `seed_wv_pll` with `DFR=solved, FR=any, CO=0`), `DiscoveryConfig`, `DiscoveryStats`, `run_discovery()`, and the runnable CLI.

### Running the Discovery CLI

Pure evolutionary run (uncapped full-set benchmark):

```bash
PYTHONPATH=src python3 -m zz_discovery.discover \
  --generations 5 --batch-size 6 \
  --out /tmp/m4_full_discovery.json
```

Resume from a checkpoint with LLM-guided bottleneck mutations (falls back cleanly to evolutionary operators if the endpoint is unavailable or returns invalid JSON):

```bash
PYTHONPATH=src python3 -m zz_discovery.discover \
  --resume results/m3_archive.json --generations 10 --batch-size 6 \
  --llm-url http://localhost:8000/v1 --llm-model local-model \
  --out results/m3_archive.json --report-md results/m3_report.md
```

## Milestone 5: Real 3x3 Solver Physics & True Twisted ZZ-CT

- **Full 8-corner / 12-edge 3x3 Engine (`rust/src/cube3x3.rs`):** Exact 18 HTM move tables where `D`, `L`, `F`, and `B` genuinely move D-layer and F2L-1 pieces out of and back into their home slots (enabling real `<R, U, D>` TTLL parking sequences), with `from_5c5e`, `is_f2l1_solved`, `to_5c5e`, and group-axiom unit tests.
- **Multi-Core 3x3 Pruning-Table IDA* Solver (`rust/src/solver3x3.rs`):**
  - 5 exact admissible pruning tables totaling **535,872 bytes (~523 KB)**: `f2l_corners_dist` (9,072), `d_edges_dist` (190,080), `e_edges_dist` (10,560), `u_corners_dist` (136,080), and `u_edges_dist` (190,080).
  - Compact backward horizon table (meet-in-the-middle accelerator) with work-stealing `std::thread::scope` parallelism across all available CPU cores.
  - Strict 3x3 verification: every returned algorithm is verified against `Cube3x3::from_5c5e(start).apply_alg(alg)` for `is_f2l1_solved() == true` and step target membership.
- **Spec Extensions (`corner_co_multiset` & `dfr_virtual_twist`):**
  - `corner_co_multiset`: optional sorted length-4 U-layer CO multiset (e.g., `(0, 0, 0, 1)`) for AUF-invariant twisted intermediate states.
  - `dfr_virtual_twist`: optional virtual DFR-slot twist conjugation (`v * S_vanilla * v^-1`) expressing **Trangium's 2022 Twisted ZZ-CT** in exact **104 Twisted TSLE + 21 PLL + 72 Twisted TTLL = 197 algorithms**.
- **Exact 21-PLL Seed (`seed_wv_pll`):** Enforces `DFR=solved, FR=solved, CO=0` (`509 Step 1 OLS-EO + 21 Step 2 PLL = 530` total, `1.39%` Step 2 skip rate).

## Verification

```bash
./scripts/check.sh
```

<!-- zz-discovery-results:start -->
## Discovery Results (M1–M7)

![M1–M7 uncapped benchmark comparison](docs/assets/m7_benchmark.png)

| Method | Algs | Skip | E[MCC] | Rec (cal.) | Total J (cal.) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| Twisted ZZ-CT (baseline, `<R,U,D,F>`) | 197 | 0.28% | 24.73 | 2.40 | 28.73 |
| Vanilla ZZ-CT (baseline) | 197 | 0.28% | 24.68 | 1.95 | 28.23 |
| `cand_g25` (Evolved ZZ-CT) | 197 | 0.28% | 24.50 | 1.95 | 28.05 |
| **`cand_g7` (LS-CP + 2GLL / CPLS)** | **200** | **0.31%** | **24.23** | 2.55 *(1.95 raw)* | 28.38 *(27.78 raw)* |
| `cand_g8` (Twisted-DFR 2GLL, stepping stone) | 292 | 0.10% | **23.64** | 2.70 *(2.10 raw)* | 32.54 *(27.94 raw)* |

*Prior art & model-error note:* `cand_g7` (`116 + 84 = 200` algs) is an independent rediscovery of **CPLS + 2GLL (ZZ-d)** (originally proposed by Baian Liu in 2009), validating that the declarative `S_mid` + MAP-Elites engine recovers real human speedcubing methods from scratch. Its `-0.45` MCC execution margin over Vanilla ZZ-CT is `< 1%` of a ~55-move solve (within `mcc.py`/`recognition.py` model error); once Step 1 CP-through-CO recognition (`+0.60` `w_cp_unoriented`) is priced in, `cand_g7` sits at `J = 28.38` alongside Vanilla ZZ-CT (`28.23`)—matching community consensus that CPLS trades faster 2GLL execution for harder last-slot CP recognition.

New to the project or just want to learn the cubing method? Start with **[METHOD.md](METHOD.md)** (plain-English guide with VisualCube diagrams & 3D demos). For full benchmarks and search math, see **[RESULTS.md](RESULTS.md)** for Conrad Rider VisualCube `S_mid` checkpoint diagrams, real solved Step 1 / Step 2 algorithm demos, and interactive `alg.cubing.net` 3D links.
<!-- zz-discovery-results:end -->
