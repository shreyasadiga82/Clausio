# Phase 4 Report: Inference and Reasoning Engine

## What Was Built
1. **`terms.py` & `unify.py`**: Lightweight `@dataclass(frozen=True, slots=True)` runtime terms (`RTAtom`, `RTVar`, `RTNum`, `RTStr`, `RTCompound`, `RTPredicateAtom`), Robinson unification with `occurs_check`, unit-compatible numeric unification, deep substitution application, and variable standardization-apart (`rename_rule`).
2. **`tabling.py`**: SLG-style memoization `TableCache` with canonical variable-normalized call keys and automatic `KBStore.version` invalidation.
3. **`builtins.py`**: Unit-aware comparisons (`<, <=, >, >=, ==, !=`), arithmetic evaluation (`is`, `+ - * /`), inclusive `between`, aggregates (`count`, `sum`, `min`, `max`, `avg`), `str_eq`, `member`, `date_diff_days`, `add_days`, `time_to_minutes`, and `within_duration`.
4. **`defeasible.py` & `proof.py`**: Strict vs. defeasible priority resolution, explicit `exception_of` defeat tracking (`DefeatRecord`), equal-priority polar/functional conflict reporting, and JSON-serializable `ProofNode` trees with compact ASCII rendering.
5. **`backward.py` & `forward.py`**: Tabled SLD backward chainer with cycle protection, NAF, and ontology `is-a` inheritance; semi-naive forward chainer with delta propagation, priority agenda, incremental `assert_facts`, and grouped aggregates.
6. **Diagnostic & Optimization Solvers**: `whynot.py` (failing premise / defeated rule explanation), `abduce.py` (minimal missing askable fact sets), `counterfactual.py` (minimal 1–2 edit flips), `solver.py` (interval propagation + CSP backtracking numeric requirement solver), and `consistency.py` (boundary-value contradiction probing, overlapping thresholds, unreachable/redundant rules, cycles, undefined predicates).
7. **`Engine` API** (`src/clausio/infer/__init__.py`): Unified `.ask`, `.why_not`, `.abduce`, `.counterfactual`, `.solve_requirement`, `.check_consistency`.

## Files Created / Modified
- `src/clausio/infer/{__init__.py,terms.py,unify.py,tabling.py,builtins.py,proof.py,defeasible.py,backward.py,forward.py,whynot.py,abduce.py,counterfactual.py,solver.py,consistency.py}`
- `tests/unit/test_infer.py`
- `tests/benchmarks/test_infer_benchmarks.py`
- `eval/reports/perf.md`
- `docs/PHASE_REPORTS/phase4.md`

## How to Run
```powershell
.venv\Scripts\pytest tests\unit\test_infer.py --cov=clausio.infer --cov-report=term-missing
.venv\Scripts\pytest tests\benchmarks\test_infer_benchmarks.py -v
.venv\Scripts\mypy src
.venv\Scripts\ruff check src tests eval
```

## Test & Verification Results
- `pytest tests\unit\test_infer.py`: **154 passed in 17.42s** (including Hypothesis property-based tests); full suite: **245 passed in 15.39s**.
- Coverage on `src/clausio/infer/`: **90%** overall (all 13 modules >= 86%).
- Classic AI benchmarks (`tests/benchmarks/test_infer_benchmarks.py`): **6/6 passed** (ancestor, cyclic graph path with tabling termination, 4-queens constraints, 8-puzzle state reachability, 3-level Tweety exception chain, 10k-rule / 50k-fact perf).
- Performance (`eval/reports/perf.md` on 10,000 rules / 50,000 facts): Mean warm query **13.13 ms**, max **18.70 ms** (well under `< 200 ms`).
- `mypy src` (strict on `clausio.infer.*`): **0 issues** across 36 source files.
- `ruff check` & `ruff format`: **0 issues**.

## Known Limits & Assumptions
- Equal-priority non-recursive rules concluding distinct values for the same subject prefix report `"conflict"` rather than silently selecting one; recursive/relational predicates (e.g., `path`, `ancestor`) remain multi-valued.
- Numeric requirement solver assumes piecewise monotonic/linear interval arithmetic per unfolded rule branch, backed by exact `BackwardChainer` feasibility verification.
