# Core Algorithms & Complexity Analysis

This document specifies the formal symbolic algorithms implemented in `src/clausio/` without statistical NLP or LLM dependencies.

## 1. Robinson Unification with Occurs Check (`infer/unify.py`)
```
function UNIFY(t1, t2, subst):
  t1 <- DEREF(t1, subst); t2 <- DEREF(t2, subst)
  if t1 == t2: return subst
  if IS_VAR(t1):
    if OCCURS(t1, t2, subst): return FAIL
    return subst U {t1 -> t2}
  if IS_VAR(t2):
    if OCCURS(t2, t1, subst): return FAIL
    return subst U {t2 -> t1}
  if IS_COMPOUND(t1) and IS_COMPOUND(t2) and FUNCTOR(t1)==FUNCTOR(t2) and ARITY(t1)==ARITY(t2):
    for a1, a2 in ZIP(t1.args, t2.args):
      subst <- UNIFY(a1, a2, subst)
      if subst is FAIL: return FAIL
    return subst
  return FAIL
```
- **Complexity:** $O(|t_1| + |t_2|)$ worst-case in tree-size with acyclic substitution lookup and depth-bounded dereferencing.

## 2. Tabled Backward Chaining (`infer/backward.py`, `infer/tabling.py`)
SLD-resolution with SLG-style active-call cycle prevention (`_in_progress`), stratified Negation as Failure (`NOT atom`), arithmetic (`is`), comparisons, `between`, and aggregates (`count`, `sum`, `min`, `max`, `avg`).
```
function SOLVE(goal, KB, subst, stack):
  canon <- CANONICAL_KEY(goal, subst)
  if canon in TABLE: return TABLE[canon]
  if canon in stack: return CYCLE_STOP
  solutions <- []
  for fact in KB.INDEXED_FACTS(goal.predicate, len(goal.args)):
    if s := UNIFY(goal, fact, subst): solutions.append((s, LEAF_PROOF(fact)))
  for rule in KB.INDEXED_RULES(goal.predicate, len(goal.args)):
    r <- RENAME_VARS(rule)
    if s0 := UNIFY(goal, r.head, subst):
      for (s_k, child_proofs) in SOLVE_BODY(r.body, KB, s0, stack U {canon}):
        solutions.append((s_k, NODE_PROOF(r, child_proofs)))
  if NOT stack: cache TABLE[canon] <- solutions
  return solutions
```
- **Complexity:** Polynomial in Herbrand base size $O(|R| \cdot B \cdot D)$ when memoized across tabled subgoals; depth cap guards non-terminating function-free chains.

## 3. Semi-Naive Forward Chaining (`infer/forward.py`)
Stratified fixpoint computation partitioned by positive dependency SCCs.
```
function FORWARD_CLOSURE(KB):
  delta <- INITIAL_FACTS(KB)
  known <- delta
  for stratum in STRATIFY_BY_NAF(KB.rules):
    while delta is non-empty:
      next_delta <- empty
      for rule in stratum:
        for subst in MATCH_BODY_USING_DELTA(rule.body, known, delta):
          derived <- APPLY(rule.head, subst)
          if derived not in known:
            known.add(derived); next_delta.add(derived)
      delta <- next_delta
  return known
```
- **Complexity:** Avoids re-evaluating old fact combinations in earlier iterations; each iteration processes only newly derived $\Delta$ facts (`O(stratum_size * |Delta|)` per wave).

## 4. Defeasible Conflict Resolution (`infer/defeasible.py`)
Implements Nute-style priority and explicit `exception_of` defeat:
```
function RESOLVE(derivations):
  active <- {d for d in derivations if d.rule_id not in DEFEATED_TARGETS(derivations)}
  best_prio <- MAX(d.priority for d in active)
  top <- {d for d in active if d.priority == best_prio}
  if MULTIPLE_DISTINCT_VALUES(top):
    return STATUS=CONFLICT, alternatives=top
  return WINNER(top), defeated=(derivations \ top)
```
- **Complexity:** $O(|D|^2)$ worst-case in candidate derivations per query predicate ($|D|$ typically small, $< 20$).

## 5. Contradiction & Consistency Prober (`infer/consistency.py`)
Detects: (a) unconditional contradictory facts, (b) overlapping-body rules with opposing heads at equal priority, (c) dead/unreachable rules whose premise cannot fire, and (d) circular rule cycles without base cases via Tarjan/DFS SCC detection (`networkx`).
- **Complexity:** $O(|V| + |E|)$ graph scan + $O(|R_p|^2)$ intra-predicate pairwise check.

## 6. Interval Constraint Requirement Solver (`infer/solver.py`)
Solves `"What minimum/maximum X do I need for goal G?"`:
1. Enumerate rules for `G` satisfying any fixed user facts.
2. Intersect lower/upper bounds (`>`, `>=`, `<`, `<=`, `between`, arithmetic shifts) on `target_predicate` along each valid rule branch.
3. Return the tightest feasible interval `[min_val, max_val]` together with binding clauses.
- **Complexity:** $O(|R_G| \cdot |body|)$ linear constraint projection over single-variable numeric intervals.

## 7. Abductive & Why-Not Analysis (`infer/abduce.py`, `infer/whynot.py`)
- **Abduction:** Collects minimal missing askable premise sets needed to satisfy a goal rule body, ranking by fewest missing facts.
- **Why-Not:** Traces each rule concluding the desired goal and records the exact first failing literal (`comparison_failed`, `negation_failed`, `rule_defeated`, or missing premise) and its source clause.

## 8. Concept Trie + Restricted Damerau-Levenshtein (`question/trie.py`, `question/fuzzy.py`)
- **Longest-Match Trie Scan:** Left-to-right greedy longest token span matching in $O(N \cdot L_{max})$ where $N$ is question token length and $L_{max}$ is max phrase length.
- **Damerau-Levenshtein (OSA):** Standard $(|a|+1)\times(|b|+1)$ dynamic programming with adjacent transposition support, bounded by length-dependent threshold $f(L) \in \{0, 1, 2, 3\}$ and per-word validation for multi-word spans.
- **Complexity:** $O(|a|\cdot |b|)$ per vocabulary candidate passing length-difference pruning.
