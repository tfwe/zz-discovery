# zz-discovery

Agentic AI cubing method discovery engine (ZZ-CT successor) targeting EO + F2L-1 (FR open) to Solved.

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

`verify_baseline_ordering()` checks 3 calibration invariants:
1. `Twisted ZZ-CT` has strictly lower total cost than `Vanilla ZZ-CT` at `alg_budget=200`.
2. `ZZ-A (Insert + ZBLL)` has strictly lower total cost than `Insert + OCLL + PLL` when alg penalty is disabled (`lambda_alg=0.0`).
3. On the `(n_algs, total_cost)` Pareto frontier at `alg_budget=200`, `Twisted ZZ-CT` is non-dominated, at least one low-alg baseline (`Insert + OCLL + PLL` or `WV + PLL`) is non-dominated, and `Twisted ZZ-CT` strictly dominates `Vanilla ZZ-CT`.

## Milestone 2: Rust 5c/5e Enumerator & Solver

### Building the Solver

The Rust crate lives at the repository root (`Cargo.toml`, `rust/src/`) with `serde` and `serde_json` as its only dependencies:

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
- `solve`: enumerates and runs the deterministic top-k solver (EO-preserving projected BFS+IDA* for `{U, D, R, L}` subsets, or non-EO split-table IDA* when `F`/`B` are present), independently verifying every returned algorithm.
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
- `discover.py`: Full-coverage `<R, U, D>` seed builders (`seed_vanilla_zz_ct`, `seed_twisted_zz_ct`, `seed_wv_pll`), `DiscoveryConfig`, `DiscoveryStats`, `run_discovery()`, and the runnable CLI.

### Running the Discovery CLI

Pure evolutionary run:

```bash
PYTHONPATH=src python3 -m zz_discovery.discover \
  --generations 10 --batch-size 6 --budget 220 \
  --out results/m3_archive.json --report-md results/m3_report.md
```

Resume from a checkpoint with LLM-guided bottleneck mutations (falls back cleanly to evolutionary operators if the endpoint is unavailable or returns invalid JSON):

```bash
PYTHONPATH=src python3 -m zz_discovery.discover \
  --resume results/m3_archive.json --generations 10 --batch-size 6 \
  --llm-url http://localhost:8000/v1 --llm-model local-model \
  --out results/m3_archive.json --report-md results/m3_report.md
```

## Verification

```bash
./scripts/check.sh
```
