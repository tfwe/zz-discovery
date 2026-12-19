# zz-discovery

Agentic AI cubing method discovery engine (ZZ-CT successor) targeting EO + F2L-1 (FR open) to Solved.

## Architecture

- **State Spec (`S_mid`):** Declarative JSON mask over the 5 active corners (`UFR, UFL, UBL, UBR, DFR`) and 5 active edges (`UF, UL, UB, UR, FR`).
- **Case Enumerator & Solver:** Symmetry-reduced enumeration and top-k alg generation over EO-preserving and non-EO move sets.
- **Evaluator:** Probability-weighted Move Count Cost (MCC), 2-sided `{U, F, R}` recognition scoring, and alg-budget penalties calibrated against Vanilla ZZ-CT, Twisted ZZ-CT, WV/OCLL+PLL, and ZBLL.
- **Outer Loop:** MAP-Elites Pareto archive over alg count and skip rate.

## Verification

```bash
./scripts/check.sh
```
