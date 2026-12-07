# Clausio Pattern Authoring Guide

Clausio extracts structured `Fact` and `Rule` objects from ingested clauses and tables **without NLP or machine learning** by compiling declarative YAML pattern specifications (`patterns/*.yaml`) into deterministic regular-expression templates paired with ontology concept resolution.

## Pattern File Structure

```yaml
patterns:
  - id: pat_example
    description: Human-readable explanation
    priority: 5
    pattern: "a student whose {METRIC:metric} is {CMP:cmp} {PCT:val} shall (not|NOT) be eligible for {OUTCOME:target}"
    emit:
      kind: rule
      priority: 5
      rule_kind: defeasible
      confidence: 0.92
      head:
        predicate: "{target|concept}"
        args: ["Var:S", "Atom:no"]
      body:
        - lit: pos
          predicate: student
          args: ["Var:S"]
        - lit: pos
          predicate: "{metric|concept}"
          args: ["Var:S", "Var:V"]
        - lit: compare
          op: "{cmp|op}"
          left: "Var:V"
          right: "{val|num}"

table_patterns:
  - id: tbl_example
    header_keywords: ["marks range", "letter grade", "grade points"]
    emit:
      kind: rule
      priority: 5
      head:
        predicate: letter_grade
        args: ["Var:S", "{col1|snake}"]
      body:
        - lit: pos
          predicate: total_marks
          args: ["Var:S", "Var:M"]
        - lit: between
          value: "Var:M"
          low: "{col0|range_low}"
          high: "{col0|range_high}"
```

## Supported Placeholders
- `{NUM:name}`: Digits (`75`, `1,500`, `8.50`) or word-numbers (`five`, `seventy-five`).
- `{PCT:name}`: Percentage literal (`75%`, `seventy-five percent`).
- `{MONEY:name}`: Currency literal (`INR 5,000`, `Rs. 1,500`, `INR 1.5 lakh`).
- `{DURATION:name}`: Duration with unit (`7 working days`, `14 days`, `12 months`, `20 hours`).
- `{RANGE:name}`: Numeric range (`between 65% and 75%`, `1 to 15 days`).
- `{CMP:name}`: Comparison phrase (`at least`, `below`, `greater than or equal to`, `not exceeding`, `<=`, `>=`).
- `{TIME:name}`: 24-hour time (`23:00 hours`, `08:30`).
- `{CLAUSE_REF:name}`: Clause citation (`Clause 4.2`, `Section 3.3(a)`).
- `{WORD:name}`: Single alphanumeric/hyphenated token.
- `{TERM:name}` / `{SUBJ:name}` / `{METRIC:name}` / `{OUTCOME:name}`: Non-greedy phrase capture.

## Syntax Constructs
- **Alternatives:** `(a|b|c)` compiles to a non-capturing alternation group.
- **Optional groups:** `[optional text]` compiles to `(?:optional text\s*)?`.
- **Exception linking:** Set `exception_of_clause: "{ref|clause_id}"` on a rule pattern whose text cites an overridden clause (e.g., `"Notwithstanding {CLAUSE_REF:ref}"`). The extraction engine resolves `{ref}` to the rule(s) emitted from that clause and ensures higher priority.

## Output Filters in `emit`
- `Var:X` -> Logical variable `X`
- `Atom:yes` -> Symbolic atom `yes`
- `Num:75:%` -> Numeric term `75%`
- `Str:text` -> Quoted string literal
- `{cap|num}` -> Extracts normalized numeric value + unit via `extract.numeric`
- `{cap|range_low}` / `{cap|range_high}` -> Lower/upper bound of a range cell or span
- `{cap|snake}` -> Lowercase `snake_case` atom
- `{cap|concept}` -> Ontology synonym lookup (`ontology/*.yaml`), falling back to `snake_case`
- `{cap|op}` -> Canonical comparison operator (`<`, `<=`, `>`, `>=`, `==`)
- `{cap|clause_id}` -> Extracted clause number (`4.2`, `3.3(a)`)

## Overlap & Conflict Resolution
When multiple patterns match overlapping character spans inside a clause (`overlap > 60%`), the engine keeps the match with the highest `(priority, span_length)`. Author general structural rules at lower priority (`3–5`) and specialized exception or domain patterns at higher priority (`7–10`).
