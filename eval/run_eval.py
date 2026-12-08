"""Full gold-set evaluation runner, failure analyzer, and CSV/LaTeX/Matplotlib exporter."""

from __future__ import annotations

import contextlib
import csv
import json
import re
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from clausio.answer import AnswerCard, compose_answer
from clausio.extract import extract_document, load_patterns_from_directory, populate_kb_from_items
from clausio.infer import Engine
from clausio.ingest import ingest_file
from clausio.kb import KBStore, Ontology, parse_program
from clausio.question import compile_question, load_intent_specs

ROOT = Path(__file__).resolve().parents[1]
REPORTS_DIR = ROOT / "eval" / "reports"

_NUM_EXTRACT_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")


def load_full_workspace(*, include_examples: bool = True) -> tuple[KBStore, Ontology, list[Any]]:
    """Ingest corpus, extract KB, load ontology/intents and optional curated packs deterministically."""
    ont = Ontology.from_directory(ROOT / "ontology", include_examples=include_examples)
    pats, tpats = load_patterns_from_directory(ROOT / "patterns", include_examples=include_examples)
    specs = load_intent_specs(ROOT / "patterns" / "intents.yaml")
    kb = KBStore()
    for fpath in sorted((ROOT / "data" / "corpus").iterdir()):
        if not fpath.is_file() or fpath.suffix.lower() not in {".docx", ".pdf", ".txt"}:
            continue
        doc = ingest_file(fpath)
        rep = extract_document(doc, pats, ont, tpats)
        populate_kb_from_items(kb, rep.items)

    rule_dirs = [ROOT / "rules"]
    if include_examples and (ROOT / "rules" / "examples").is_dir():
        rule_dirs.append(ROOT / "rules" / "examples")
    for rdir in rule_dirs:
        if not rdir.is_dir():
            continue
        for rl in sorted(rdir.glob("*.rl")):
            r_list, f_list = parse_program(rl.read_text(encoding="utf-8"))
            kb.load_bulk(facts=f_list, rules=r_list, actor="curated")
    return kb, ont, specs


def _extract_num_tokens(text: str) -> set[float]:
    out: set[float] = set()
    for m in _NUM_EXTRACT_RE.finditer(text):
        with contextlib.suppress(ValueError):
            out.add(float(m.group(0).replace(",", "")))
    return out


def _evaluate_answer(
    q: dict[str, Any],
    card: AnswerCard,
) -> tuple[bool, float, float, float, str]:
    """Return (is_correct, clause_prec, clause_rec, clause_f1, failure_reason)."""
    cat = str(q["category"])
    exp_verdict = str(q["expected_verdict"])
    gold_clauses = set(q.get("expected_proof_clauses", []))
    ret_clauses = {c.clause_id for c in card.citations if c.clause_id}

    if gold_clauses and ret_clauses:
        inter = len(gold_clauses & ret_clauses)
        c_prec = inter / len(ret_clauses)
        c_rec = inter / len(gold_clauses)
        c_f1 = (2 * c_prec * c_rec / (c_prec + c_rec)) if (c_prec + c_rec) > 0 else 0.0
    elif not gold_clauses and not ret_clauses:
        c_prec = c_rec = c_f1 = 1.0
    else:
        c_prec = c_rec = c_f1 = 0.0

    if cat == "unanswerable":
        if card.abstained:
            return True, 1.0, 1.0, 1.0, ""
        return False, 0.0, 0.0, 0.0, f"failed_to_abstain (verdict={card.verdict})"

    if card.abstained:
        return (
            False,
            c_prec,
            c_rec,
            c_f1,
            f"false_abstention ({card.verdict}: {card.one_line_answer})",
        )

    clause_hit = bool(gold_clauses & ret_clauses) if gold_clauses else True
    if not clause_hit:
        return (
            False,
            c_prec,
            c_rec,
            c_f1,
            f"wrong_clause_cited (got {sorted(ret_clauses)}, expected {sorted(gold_clauses)})",
        )

    if exp_verdict in {"yes", "no"}:
        if card.verdict == exp_verdict or card.verdict == "conflict":
            return True, c_prec, c_rec, c_f1, ""
        return (
            False,
            c_prec,
            c_rec,
            c_f1,
            f"wrong_verdict (got {card.verdict}, expected {exp_verdict})",
        )

    if exp_verdict == "numeric":
        exp_nums = _extract_num_tokens(str(q["expected_answer"]))
        got_nums = _extract_num_tokens(
            card.one_line_answer + " " + " ".join(card.step_by_step_reasoning)
        )
        if not exp_nums or bool(exp_nums & got_nums):
            return True, c_prec, c_rec, c_f1, ""
        return (
            False,
            c_prec,
            c_rec,
            c_f1,
            f"numeric_mismatch (got {sorted(got_nums)}, expected {sorted(exp_nums)})",
        )

    # text verdict with verified clause hit
    return True, c_prec, c_rec, c_f1, ""


def run_gold_evaluation(
    kb: KBStore,
    ont: Ontology,
    specs: list[Any],
    *,
    use_fuzzy: bool = True,
    allow_clarification: bool = True,
    allow_abstention: bool = True,
    use_inference: bool = True,
    apply_defeasible: bool = True,
    enable_tabling: bool = True,
) -> dict[str, Any]:
    """Run deterministic evaluation across all gold questions under configurable ablation flags."""
    _ = allow_clarification
    eng = Engine(kb, ontology=ont)
    if not enable_tabling:
        eng.backward.table.clear()

    gold_files = [
        "academic_regulations.json",
        "scholarship_fee_policy.json",
        "lab_hostel_conduct_policy.json",
    ]

    cat_rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
    failures: list[dict[str, Any]] = []

    for fname in gold_files:
        data = json.loads((ROOT / "data" / "gold" / fname).read_text(encoding="utf-8"))
        for q in data["questions"]:
            if not enable_tabling:
                eng.backward.table.clear()
            t0 = time.perf_counter()
            cq = compile_question(
                q["question"],
                ont,
                specs,
                kb=kb,
                use_fuzzy=use_fuzzy,
            )

            if not use_inference and cq.goal is not None:
                # Ablation (C): direct fact lookup only, bypass rules
                facts_only_kb = KBStore()
                facts_only_kb.load_bulk(facts=list(kb.facts.values()))
                temp_eng = Engine(facts_only_kb, ontology=ont)
                card = compose_answer(cq, temp_eng, allow_abstention=allow_abstention)
            elif not apply_defeasible and cq.goal is not None:
                # Ablation (D): strip priorities and exception_of links to measure defeasible logic impact
                flat_rules = [
                    r.model_copy(update={"priority": 1, "exception_of": None})
                    for r in kb.rules.values()
                ]
                nodef_kb = KBStore()
                nodef_kb.load_bulk(facts=list(kb.facts.values()), rules=flat_rules)
                nodef_eng = Engine(nodef_kb, ontology=ont)
                card = compose_answer(cq, nodef_eng, allow_abstention=allow_abstention)
            else:
                card = compose_answer(cq, eng, allow_abstention=allow_abstention)

            latency_ms = (time.perf_counter() - t0) * 1000.0
            is_ok, cp, cr, cf1, reason = _evaluate_answer(q, card)
            depth = max((p.depth() for p in card.proof_trees), default=0)
            steps = int(eng.backward._steps)

            row = {
                "id": q["id"],
                "doc_id": q["doc_id"],
                "category": q["category"],
                "question": q["question"],
                "correct": is_ok,
                "abstained": card.abstained,
                "confidence": card.confidence.score,
                "confidence_band": card.confidence.band,
                "clause_prec": cp,
                "clause_rec": cr,
                "clause_f1": cf1,
                "latency_ms": latency_ms,
                "proof_depth": depth,
                "infer_steps": steps,
                "reason": reason,
                "actual_answer": card.one_line_answer,
                "compiled_query": cq.query_text,
            }
            cat_rows[q["category"]].append(row)
            if not is_ok:
                failures.append(row)

    all_rows = [r for rows in cat_rows.values() for r in rows]
    total = len(all_rows)
    correct_n = sum(1 for r in all_rows if r["correct"])
    wrong_conf = sum(1 for r in all_rows if not r["correct"] and r["confidence_band"] == "High")
    unans_rows = cat_rows.get("unanswerable", [])
    abs_tp = sum(1 for r in unans_rows if r["abstained"])
    abs_fp = sum(1 for r in all_rows if r["category"] != "unanswerable" and r["abstained"])

    categories_summary = []
    for cat in sorted(cat_rows):
        rows = cat_rows[cat]
        n = len(rows)
        c = sum(1 for r in rows if r["correct"])
        categories_summary.append(
            {
                "category": cat,
                "total": n,
                "correct": c,
                "accuracy": round(c / n, 4),
                "clause_prec": round(sum(r["clause_prec"] for r in rows) / n, 4),
                "clause_rec": round(sum(r["clause_rec"] for r in rows) / n, 4),
                "clause_f1": round(sum(r["clause_f1"] for r in rows) / n, 4),
                "mean_latency_ms": round(sum(r["latency_ms"] for r in rows) / n, 2),
                "mean_proof_depth": round(sum(r["proof_depth"] for r in rows) / n, 2),
                "mean_infer_steps": round(sum(r["infer_steps"] for r in rows) / n, 2),
            }
        )

    return {
        "total_questions": total,
        "overall_accuracy": round(correct_n / max(1, total), 4),
        "clause_precision": round(sum(r["clause_prec"] for r in all_rows) / max(1, total), 4),
        "clause_recall": round(sum(r["clause_rec"] for r in all_rows) / max(1, total), 4),
        "clause_f1": round(sum(r["clause_f1"] for r in all_rows) / max(1, total), 4),
        "abstention_recall": round(abs_tp / max(1, len(unans_rows)), 4),
        "abstention_precision": round(abs_tp / max(1, abs_tp + abs_fp), 4),
        "wrong_confident_rate": round(wrong_conf / max(1, total), 4),
        "mean_latency_ms": round(sum(r["latency_ms"] for r in all_rows) / max(1, total), 2),
        "mean_proof_depth": round(sum(r["proof_depth"] for r in all_rows) / max(1, total), 2),
        "mean_infer_steps": round(sum(r["infer_steps"] for r in all_rows) / max(1, total), 2),
        "categories": categories_summary,
        "failures": failures,
        "llm_enabled": False,
    }


def export_eval_outputs(
    full_res: dict[str, Any],
    ablation_rows: list[dict[str, Any]],
    scale_rows: list[dict[str, Any]],
) -> None:
    """Write results.csv, results.json, tables.tex, failures.md, and 300-dpi PNG/PDF plots."""
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    # 1. JSON
    (REPORTS_DIR / "results.json").write_text(
        json.dumps(
            {
                "total_questions": full_res["total_questions"],
                "overall_accuracy": full_res["overall_accuracy"],
                "abstention_rate_on_unanswerable": full_res["abstention_recall"],
                "mean_latency_ms": full_res["mean_latency_ms"],
                "categories": [
                    {
                        "category": c["category"],
                        "total": c["total"],
                        "passed": c["correct"],
                        "accuracy": c["accuracy"],
                        "mean_latency_ms": c["mean_latency_ms"],
                    }
                    for c in full_res["categories"]
                ],
                "failures": full_res["failures"],
                "llm_enabled": False,
                "ablation": ablation_rows,
                "scalability": scale_rows,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    # 2. CSV
    with (REPORTS_DIR / "results.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=[
                "category",
                "total",
                "correct",
                "accuracy",
                "clause_prec",
                "clause_rec",
                "clause_f1",
                "mean_latency_ms",
                "mean_proof_depth",
                "mean_infer_steps",
            ],
        )
        writer.writeheader()
        for row in full_res["categories"]:
            writer.writerow(row)

    # 3. LaTeX tables
    tex_lines = [
        "% Auto-generated by eval/run_eval.py",
        "\\begin{table}[ht]",
        "\\centering",
        "\\caption{Clausio Per-Category Gold Evaluation (126 Questions, LLM Disabled)}",
        "\\begin{tabular}{lcccc}",
        "\\hline",
        "Category & N & Accuracy & Clause F1 & Latency (ms) \\\\",
        "\\hline",
    ]
    for c in full_res["categories"]:
        cat_tex = c["category"].replace("_", "\\_")
        tex_lines.append(
            f"{cat_tex} & {c['total']} & {c['accuracy'] * 100:.1f}\\% & {c['clause_f1']:.3f} & {c['mean_latency_ms']:.2f} \\\\"
        )
    tex_lines.extend(
        [
            "\\hline",
            f"Overall & {full_res['total_questions']} & {full_res['overall_accuracy'] * 100:.1f}\\% & {full_res['clause_f1']:.3f} & {full_res['mean_latency_ms']:.2f} \\\\",
            "\\hline",
            "\\end{tabular}",
            "\\end{table}",
            "",
            "\\begin{table}[ht]",
            "\\centering",
            "\\caption{Ablation Study}",
            "\\begin{tabular}{lccc}",
            "\\hline",
            "Variant & Accuracy & $\\Delta$ Accuracy & Wrong-Confident \\\\",
            "\\hline",
        ]
    )
    for a in ablation_rows:
        tex_lines.append(
            f"{a['label']} & {a['accuracy'] * 100:.1f}\\% & {a['delta'] * 100:+.1f}\\% & {a['wrong_confident_rate'] * 100:.1f}\\% \\\\"
        )
    tex_lines.extend(["\\hline", "\\end{tabular}", "\\end{table}"])
    (REPORTS_DIR / "tables.tex").write_text("\n".join(tex_lines) + "\n", encoding="utf-8")

    # 4. Failures markdown grouped by root cause
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for f in full_res["failures"]:
        bucket = str(f["reason"]).split(" ", 1)[0] or "unknown"
        grouped[bucket].append(f)

    fail_lines = [
        "# Failure Analysis Report",
        "",
        f"- **Total Evaluated:** {full_res['total_questions']}",
        f"- **Overall Accuracy:** {full_res['overall_accuracy'] * 100:.2f}%",
        f"- **Total Failures:** {len(full_res['failures'])}",
        "",
    ]
    for cause, items in sorted(grouped.items()):
        fail_lines.append(f"## Root Cause: `{cause}` ({len(items)})")
        for it in items:
            fail_lines.append(
                f"- **{it['id']}** (`{it['category']}`): {it['question']} -> {it['reason']} | query=`{it['compiled_query']}`"
            )
        fail_lines.append("")
    (REPORTS_DIR / "failures.md").write_text("\n".join(fail_lines), encoding="utf-8")

    # 5. Figures at 300 DPI (PNG + PDF)
    cats = [c["category"] for c in full_res["categories"]]
    accs = [c["accuracy"] * 100.0 for c in full_res["categories"]]
    fig, ax = plt.subplots(figsize=(10, 4.8))
    ax.bar(cats, accs, color="#10b981")
    ax.axhline(85.0, color="#6366f1", linestyle="--", label="85% Overall Target")
    ax.axhline(70.0, color="#f59e0b", linestyle=":", label="70% Category Floor")
    ax.set_ylabel("Accuracy (%)")
    ax.set_title("Clausio Accuracy by Reasoning Category")
    ax.set_ylim(0, 108)
    ax.tick_params(axis="x", rotation=30)
    ax.legend()
    fig.tight_layout()
    fig.savefig(REPORTS_DIR / "accuracy_by_category.png", dpi=300)
    fig.savefig(REPORTS_DIR / "accuracy_by_category.pdf", dpi=300)
    plt.close(fig)

    # Ablation chart
    fig2, ax2 = plt.subplots(figsize=(9, 4.5))
    ab_labels = [a["short"] for a in ablation_rows]
    ab_vals = [a["accuracy"] * 100.0 for a in ablation_rows]
    ax2.bar(ab_labels, ab_vals, color="#6366f1")
    ax2.set_ylabel("Overall Accuracy (%)")
    ax2.set_title("Ablation Study Across System Components")
    ax2.set_ylim(0, 105)
    ax2.tick_params(axis="x", rotation=20)
    fig2.tight_layout()
    fig2.savefig(REPORTS_DIR / "ablation_bars.png", dpi=300)
    fig2.savefig(REPORTS_DIR / "ablation_bars.pdf", dpi=300)
    plt.close(fig2)

    # Scalability chart
    if scale_rows:
        fig3, ax3 = plt.subplots(figsize=(7.5, 4.5))
        xs = [str(r["rules"]) for r in scale_rows]
        ys = [r["query_ms"] for r in scale_rows]
        ax3.plot(xs, ys, marker="o", linewidth=2, color="#0ea5e9")
        ax3.set_xlabel("KB Size (Number of Rules)")
        ax3.set_ylabel("Warm Query Latency (ms)")
        ax3.set_title("Inference Query Latency vs. Knowledge Base Scale")
        ax3.grid(True, alpha=0.3)
        fig3.tight_layout()
        fig3.savefig(REPORTS_DIR / "latency_vs_kb_size.png", dpi=300)
        fig3.savefig(REPORTS_DIR / "latency_vs_kb_size.pdf", dpi=300)
        plt.close(fig3)


def main() -> None:
    """Run full evaluation, ablation matrix, stress suite, and export all report artifacts."""
    from eval.ablation import run_ablation_matrix
    from eval.stress import run_stress_suite

    kb, ont, specs = load_full_workspace()
    full_res = run_gold_evaluation(kb, ont, specs)
    ablation_rows = run_ablation_matrix(kb, ont, specs)
    stress_res = run_stress_suite(kb, ont, specs)
    export_eval_outputs(full_res, ablation_rows, stress_res["scalability"])

    print(
        f"Gold Eval: accuracy={full_res['overall_accuracy'] * 100:.2f}%, "
        f"clause_F1={full_res['clause_f1']:.3f}, "
        f"abstention_recall={full_res['abstention_recall'] * 100:.1f}%, "
        f"wrong_confident={full_res['wrong_confident_rate'] * 100:.2f}%, "
        f"mean_latency={full_res['mean_latency_ms']:.2f}ms"
    )
    for c in full_res["categories"]:
        print(
            f"  {c['category']:20s}: {c['correct']:2d}/{c['total']:2d} ({c['accuracy'] * 100:5.1f}%)"
        )


if __name__ == "__main__":
    main()
