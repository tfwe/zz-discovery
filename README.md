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

## Verification

```bash
./scripts/check.sh
```
