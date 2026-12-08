"""Strict multi-split evaluation runner (Dev / Held-Out / Paraphrase), ablations, and exporters."""

from __future__ import annotations

import csv
import json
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
from eval.scoring import ScoreOutcome, bootstrap_ci, score_answer

ROOT = Path(__file__).resolve().parents[1]
REPORTS_DIR = ROOT / "eval" / "reports"


def load_full_workspace(
    *, include_examples: bool = True, use_universal: bool = True
) -> tuple[KBStore, Ontology, list[Any]]:
    """Ingest corpus, extract KB, load ontology/intents and optional curated packs."""
    if not include_examples and use_universal:
        from clausio.api.state import AppState

        st = AppState(
            preload_corpus=False,
            require_auth=False,
            include_examples=False,
            db_path=":memory:",
        )
        for fpath in sorted((ROOT / "data" / "corpus").iterdir()):
            if fpath.is_file() and fpath.suffix.lower() in {".docx", ".pdf", ".txt"}:
                st.ingest_and_extract(fpath, doc_id=fpath.stem)
        for cid, c in st.kb.concepts.items():
            st.ontology.concepts.setdefault(cid, c)
        return st.kb, st.ontology, st.intent_specs

    ont = Ontology.from_directory(ROOT / "ontology", include_examples=include_examples)
    pats, tpats = load_patterns_from_directory(ROOT / "patterns", include_examples=include_examples)
    specs = load_intent_specs(ROOT / "patterns" / "intents.yaml")
    kb = KBStore()
    for fpath in sorted((ROOT / "data" / "corpus").iterdir()):
        if not fpath.is_file() or fpath.suffix.lower() not in {".docx", ".pdf", ".txt"}:
            continue
        doc = ingest_file(fpath)
        rep = extract_document(doc, pats, ont, tpats, use_universal=use_universal)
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


def load_heldout_workspace(
    *, include_examples: bool = False, use_universal: bool = True
) -> tuple[KBStore, Ontology, list[Any]]:
    """Ingest the 4 unseen held-out documents using the production universal/induced pipeline."""
    from clausio.api.state import AppState

    st = AppState(
        preload_corpus=False,
        require_auth=False,
        include_examples=include_examples,
        db_path=":memory:",
    )
    if not use_universal:
        st.kb = KBStore()
        for fpath in sorted((ROOT / "data" / "heldout").iterdir()):
            if not fpath.is_file() or fpath.suffix.lower() not in {".docx", ".pdf", ".txt"}:
                continue
            doc = ingest_file(fpath)
            rep = extract_document(
                doc, st.patterns, st.ontology, st.table_patterns, use_universal=False
            )
            populate_kb_from_items(st.kb, rep.items)
        return st.kb, st.ontology, st.intent_specs

    for fpath in sorted((ROOT / "data" / "heldout").iterdir()):
        if fpath.is_file() and fpath.suffix.lower() in {".docx", ".pdf", ".txt"}:
            st.ingest_and_extract(fpath, doc_id=fpath.stem)
    for cid, c in st.kb.concepts.items():
        st.ontology.concepts.setdefault(cid, c)
    return st.kb, st.ontology, st.intent_specs


def load_dev_questions() -> list[dict[str, Any]]:
    """Load unmodified Dev questions (126) enriched with companion dev_expected_facts.json."""
    ef_path = ROOT / "data" / "gold" / "dev_expected_facts.json"
    ef_map: dict[str, list[str]] = (
        json.loads(ef_path.read_text(encoding="utf-8")) if ef_path.is_file() else {}
    )
    out: list[dict[str, Any]] = []
    for fname in (
        "academic_regulations.json",
        "scholarship_fee_policy.json",
        "lab_hostel_conduct_policy.json",
    ):
        data = json.loads((ROOT / "data" / "gold" / fname).read_text(encoding="utf-8"))
        for q in data["questions"]:
            q_copy = dict(q)
            if q["id"] in ef_map and "expected_facts" not in q_copy:
                q_copy["expected_facts"] = ef_map[q["id"]]
            out.append(q_copy)
    return out


def load_heldout_questions() -> list[dict[str, Any]]:
    """Load frozen Held-Out Test split (>= 60 questions across >= 8 categories)."""
    data = json.loads(
        (ROOT / "data" / "heldout" / "heldout_questions.json").read_text(encoding="utf-8")
    )
    return list(data["questions"])


def load_paraphrase_questions() -> list[dict[str, Any]]:
    """Load frozen Blind Paraphrase split (>= 60 rewritten dev questions)."""
    data = json.loads(
        (ROOT / "data" / "eval" / "paraphrase_questions.json").read_text(encoding="utf-8")
    )
    return list(data["questions"])


def evaluate_split(
    kb: KBStore,
    ont: Ontology,
    specs: list[Any],
    questions: list[dict[str, Any]],
    *,
    split_name: str = "dev",
    use_fuzzy: bool = True,
    allow_clarification: bool = True,
    allow_abstention: bool = True,
    use_inference: bool = True,
    apply_defeasible: bool = True,
    enable_tabling: bool = True,
) -> dict[str, Any]:
    """Run strict deterministic evaluation across a question split."""
    _ = allow_clarification
    eng = Engine(kb, ontology=ont)
    if not enable_tabling:
        eng.backward.table.clear()

    cat_rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
    failures: list[dict[str, Any]] = []
    wrong_confident_rows: list[dict[str, Any]] = []

    for q in questions:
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
            facts_only_kb = KBStore()
            facts_only_kb.load_bulk(facts=list(kb.facts.values()))
            temp_eng = Engine(facts_only_kb, ontology=ont)
            card: AnswerCard = compose_answer(cq, temp_eng, allow_abstention=allow_abstention)
        elif not apply_defeasible and cq.goal is not None:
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
        sc: ScoreOutcome = score_answer(q, card)
        depth = max((p.depth() for p in card.proof_trees), default=0)
        steps = int(eng.backward._steps)

        row = {
            "id": q["id"],
            "split": split_name,
            "doc_id": q["doc_id"],
            "category": q["category"],
            "question": q["question"],
            "correct": sc.correct,
            "abstained": card.abstained,
            "verdict": card.verdict,
            "expected_verdict": q["expected_verdict"],
            "confidence": card.confidence.score,
            "confidence_band": card.confidence.band,
            "clause_prec": sc.clause_precision,
            "clause_rec": sc.clause_recall,
            "clause_f1": sc.clause_f1,
            "latency_ms": latency_ms,
            "proof_depth": depth,
            "infer_steps": steps,
            "reason": sc.reason,
            "actual_answer": card.one_line_answer,
            "compiled_query": cq.query_text,
            "abs_tp": sc.abstention_tp,
            "abs_fp": sc.abstention_fp,
            "abs_fn": sc.abstention_fn,
        }
        cat_rows[q["category"]].append(row)
        if not sc.correct:
            failures.append(row)
            if card.confidence.band == "High":
                wrong_confident_rows.append(row)

    all_rows = [r for rows in cat_rows.values() for r in rows]
    total = len(all_rows)
    correct_vals = [1.0 if r["correct"] else 0.0 for r in all_rows]
    f1_vals = [float(r["clause_f1"]) for r in all_rows]
    correct_n = int(sum(correct_vals))
    wrong_conf_n = len(wrong_confident_rows)
    unans_rows = cat_rows.get("unanswerable", [])
    abs_tp = sum(1 for r in unans_rows if r["abstained"])
    abs_fp = sum(1 for r in all_rows if r["category"] != "unanswerable" and r["abstained"])

    acc_ci = bootstrap_ci(correct_vals, seed=2026)
    f1_ci = bootstrap_ci(f1_vals, seed=2026)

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
                "passed": c,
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
        "split": split_name,
        "total_questions": total,
        "overall_accuracy": round(correct_n / max(1, total), 4),
        "accuracy_ci_95": [acc_ci[0], acc_ci[1]],
        "clause_precision": round(sum(r["clause_prec"] for r in all_rows) / max(1, total), 4),
        "clause_recall": round(sum(r["clause_rec"] for r in all_rows) / max(1, total), 4),
        "clause_f1": round(sum(f1_vals) / max(1, total), 4),
        "clause_f1_ci_95": [f1_ci[0], f1_ci[1]],
        "abstention_recall": round(abs_tp / max(1, len(unans_rows)), 4),
        "abstention_precision": round(abs_tp / max(1, abs_tp + abs_fp), 4),
        "false_abstentions": abs_fp,
        "failed_abstentions": sum(1 for r in unans_rows if not r["abstained"]),
        "wrong_confident_count": wrong_conf_n,
        "wrong_confident_rate": round(wrong_conf_n / max(1, total), 4),
        "wrong_confident_items": wrong_confident_rows,
        "mean_latency_ms": round(sum(r["latency_ms"] for r in all_rows) / max(1, total), 2),
        "mean_proof_depth": round(sum(r["proof_depth"] for r in all_rows) / max(1, total), 2),
        "mean_infer_steps": round(sum(r["infer_steps"] for r in all_rows) / max(1, total), 2),
        "categories": categories_summary,
        "failures": failures,
        "llm_enabled": False,
    }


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
    """Run strict evaluation on the Dev split (backward-compatible wrapper)."""
    return evaluate_split(
        kb,
        ont,
        specs,
        load_dev_questions(),
        split_name="dev",
        use_fuzzy=use_fuzzy,
        allow_clarification=allow_clarification,
        allow_abstention=allow_abstention,
        use_inference=use_inference,
        apply_defeasible=apply_defeasible,
        enable_tabling=enable_tabling,
    )


def export_eval_outputs(
    dev_res: dict[str, Any],
    heldout_res: dict[str, Any],
    para_res: dict[str, Any],
    ablation_rows: list[dict[str, Any]],
    scale_rows: list[dict[str, Any]],
) -> None:
    """Write strict multi-split results.json, results.csv, tables.tex, failures.md, and 300-dpi charts."""
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    splits = [dev_res, heldout_res, para_res]

    # 1. JSON
    payload = {
        "evaluated": True,
        "scorer": "strict_v2",
        "llm_enabled": False,
        "total_questions": dev_res["total_questions"],
        "overall_accuracy": dev_res["overall_accuracy"],
        "accuracy_ci_95": dev_res["accuracy_ci_95"],
        "clause_f1": dev_res["clause_f1"],
        "clause_f1_ci_95": dev_res["clause_f1_ci_95"],
        "abstention_rate_on_unanswerable": dev_res["abstention_recall"],
        "wrong_confident_rate": dev_res["wrong_confident_rate"],
        "mean_latency_ms": dev_res["mean_latency_ms"],
        "categories": dev_res["categories"],
        "failures": dev_res["failures"],
        "splits": {
            sp["split"]: {
                k: sp[k]
                for k in (
                    "split",
                    "total_questions",
                    "overall_accuracy",
                    "accuracy_ci_95",
                    "clause_precision",
                    "clause_recall",
                    "clause_f1",
                    "clause_f1_ci_95",
                    "abstention_recall",
                    "abstention_precision",
                    "false_abstentions",
                    "failed_abstentions",
                    "wrong_confident_count",
                    "wrong_confident_rate",
                    "mean_latency_ms",
                    "categories",
                    "failures",
                )
            }
            for sp in splits
        },
        "ablation": ablation_rows,
        "scalability": scale_rows,
    }
    (REPORTS_DIR / "results.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    # 2. CSV
    with (REPORTS_DIR / "results.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=[
                "split",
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
        for sp in splits:
            for c in sp["categories"]:
                writer.writerow(
                    {
                        "split": sp["split"],
                        "category": c["category"],
                        "total": c["total"],
                        "correct": c["correct"],
                        "accuracy": c["accuracy"],
                        "clause_prec": c["clause_prec"],
                        "clause_rec": c["clause_rec"],
                        "clause_f1": c["clause_f1"],
                        "mean_latency_ms": c["mean_latency_ms"],
                        "mean_proof_depth": c["mean_proof_depth"],
                        "mean_infer_steps": c["mean_infer_steps"],
                    }
                )

    # 3. LaTeX tables
    tex_lines = [
        "% Auto-generated by eval/run_eval.py (Strict Evaluation v2)",
        "\\begin{table}[ht]",
        "\\centering",
        "\\caption{Clausio Strict Three-Split Benchmark Summary (95\\% Bootstrap CI, Seed=2026, LLM Disabled)}",
        "\\begin{tabular}{lccccccc}",
        "\\hline",
        "Split & N & Accuracy & 95\\% CI & Clause F1 & Abstain Rec & Wrong-Conf & Latency (ms) \\\\",
        "\\hline",
    ]
    for sp in splits:
        ci = sp["accuracy_ci_95"]
        tex_lines.append(
            f"{sp['split'].title()} & {sp['total_questions']} & {sp['overall_accuracy'] * 100:.1f}\\% & "
            f"[{ci[0] * 100:.1f}, {ci[1] * 100:.1f}]\\% & {sp['clause_f1']:.3f} & "
            f"{sp['abstention_recall'] * 100:.1f}\\% & {sp['wrong_confident_rate'] * 100:.2f}\\% & "
            f"{sp['mean_latency_ms']:.2f} \\\\"
        )
    tex_lines.extend(
        [
            "\\hline",
            "\\end{tabular}",
            "\\end{table}",
            "",
            "\\begin{table}[ht]",
            "\\centering",
            "\\caption{Dev Per-Category Evaluation Breakdown (126 Questions, Strict Scorer)}",
            "\\begin{tabular}{lcccc}",
            "\\hline",
            "Category & N & Accuracy & Clause F1 & Latency (ms) \\\\",
            "\\hline",
        ]
    )
    for c in dev_res["categories"]:
        cat_tex = c["category"].replace("_", "\\_")
        tex_lines.append(
            f"{cat_tex} & {c['total']} & {c['accuracy'] * 100:.1f}\\% & {c['clause_f1']:.3f} & {c['mean_latency_ms']:.2f} \\\\"
        )
    tex_lines.extend(
        [
            "\\hline",
            f"Overall & {dev_res['total_questions']} & {dev_res['overall_accuracy'] * 100:.1f}\\% & {dev_res['clause_f1']:.3f} & {dev_res['mean_latency_ms']:.2f} \\\\",
            "\\hline",
            "\\end{tabular}",
            "\\end{table}",
            "",
            "\\begin{table}[ht]",
            "\\centering",
            "\\caption{Multi-Split Ablation Study (Strict Scorer)}",
            "\\begin{tabular}{lccccc}",
            "\\hline",
            "Variant & Dev Acc & $\\Delta$ Dev & Held-Out Acc & Para Acc & Wrong-Conf \\\\",
            "\\hline",
        ]
    )
    for a in ablation_rows:
        tex_lines.append(
            f"{a['label']} & {a['accuracy'] * 100:.1f}\\% & {a['delta'] * 100:+.1f}\\% & "
            f"{a['heldout_accuracy'] * 100:.1f}\\% & {a['paraphrase_accuracy'] * 100:.1f}\\% & "
            f"{a['wrong_confident_rate'] * 100:.2f}\\% \\\\"
        )
    tex_lines.extend(["\\hline", "\\end{tabular}", "\\end{table}"])
    (REPORTS_DIR / "tables.tex").write_text("\n".join(tex_lines) + "\n", encoding="utf-8")

    # 4. Failures markdown across all 3 splits + explicit wrong-confident High audit
    fail_lines = ["# Strict Failure Analysis Report (v2)", ""]
    for sp in splits:
        fail_lines.append(f"## Split: `{sp['split']}` ({sp['total_questions']} questions)")
        fail_lines.append(
            f"- Accuracy: **{sp['overall_accuracy'] * 100:.2f}%** "
            f"(95% CI [{sp['accuracy_ci_95'][0] * 100:.1f}%, {sp['accuracy_ci_95'][1] * 100:.1f}%])"
        )
        fail_lines.append(
            f"- Clause F1: **{sp['clause_f1']:.3f}** | Wrong-Confident Rate: **{sp['wrong_confident_rate'] * 100:.2f}%** "
            f"({sp['wrong_confident_count']}/{sp['total_questions']})"
        )
        wc_items = sp["wrong_confident_items"]
        if wc_items:
            fail_lines.append(
                f"### Wrong-Confident (High Band) Bugs in `{sp['split']}` ({len(wc_items)})"
            )
            for wci in wc_items:
                fail_lines.append(
                    f"- **{wci['id']}** (`{wci['category']}`): {wci['question']} -> `{wci['reason']}` | got `{wci['actual_answer']}`"
                )
        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for f in sp["failures"]:
            bucket = str(f["reason"]).split(" ", 1)[0] or "unknown"
            grouped[bucket].append(f)
        for cause, items in sorted(grouped.items()):
            fail_lines.append(f"### Root Cause: `{cause}` ({len(items)})")
            for it in items:
                fail_lines.append(
                    f"- **{it['id']}** (`{it['category']}`, conf={it['confidence_band']}): {it['question']} -> {it['reason']} | got=`{it['actual_answer']}`"
                )
        fail_lines.append("")
    (REPORTS_DIR / "failures.md").write_text("\n".join(fail_lines), encoding="utf-8")

    # 5. Charts at 300 DPI
    cats = [c["category"] for c in dev_res["categories"]]
    accs = [c["accuracy"] * 100.0 for c in dev_res["categories"]]
    fig, ax = plt.subplots(figsize=(10, 4.8))
    ax.bar(cats, accs, color="#10b981")
    ax.axhline(90.0, color="#6366f1", linestyle="--", label="90% Dev Target")
    ax.set_ylabel("Strict Accuracy (%)")
    ax.set_title("Clausio Strict Dev Accuracy by Reasoning Category")
    ax.set_ylim(0, 108)
    ax.tick_params(axis="x", rotation=30)
    ax.legend()
    fig.tight_layout()
    fig.savefig(REPORTS_DIR / "accuracy_by_category.png", dpi=300)
    fig.savefig(REPORTS_DIR / "accuracy_by_category.pdf", dpi=300)
    plt.close(fig)

    # Three-split comparison chart with 95% bootstrap error bars
    fig_s, ax_s = plt.subplots(figsize=(7.5, 4.5))
    sp_names = [s["split"].title() for s in splits]
    sp_accs = [s["overall_accuracy"] * 100.0 for s in splits]
    yerr_lo = [
        max(0.0, s["overall_accuracy"] * 100.0 - s["accuracy_ci_95"][0] * 100.0) for s in splits
    ]
    yerr_hi = [
        max(0.0, s["accuracy_ci_95"][1] * 100.0 - s["overall_accuracy"] * 100.0) for s in splits
    ]
    ax_s.bar(
        sp_names,
        sp_accs,
        yerr=[yerr_lo, yerr_hi],
        capsize=6,
        color=["#10b981", "#0ea5e9", "#6366f1"],
    )
    ax_s.axhline(70.0, color="#f59e0b", linestyle=":", label="70% Held-Out Target")
    ax_s.axhline(80.0, color="#8b5cf6", linestyle="--", label="80% Paraphrase Target")
    ax_s.set_ylabel("Strict Accuracy (%)")
    ax_s.set_title("Three-Split Benchmark Comparison (95% Bootstrap CI)")
    ax_s.set_ylim(0, 108)
    ax_s.legend()
    fig_s.tight_layout()
    fig_s.savefig(REPORTS_DIR / "split_comparison.png", dpi=300)
    fig_s.savefig(REPORTS_DIR / "split_comparison.pdf", dpi=300)
    plt.close(fig_s)

    # Ablation chart
    fig2, ax2 = plt.subplots(figsize=(10, 4.6))
    ab_labels = [a["short"] for a in ablation_rows]
    ab_vals = [a["accuracy"] * 100.0 for a in ablation_rows]
    ax2.bar(ab_labels, ab_vals, color="#6366f1")
    ax2.set_ylabel("Strict Dev Accuracy (%)")
    ax2.set_title("Ablation Study Across System Components (Dev / Univ vs Curated)")
    ax2.set_ylim(0, 105)
    ax2.tick_params(axis="x", rotation=22)
    fig2.tight_layout()
    fig2.savefig(REPORTS_DIR / "ablation_bars.png", dpi=300)
    fig2.savefig(REPORTS_DIR / "ablation_bars.pdf", dpi=300)
    plt.close(fig2)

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
    """Run full 3-split evaluation, ablation matrix, stress suite, and export report artifacts."""
    from eval.ablation import run_ablation_matrix
    from eval.stress import run_stress_suite

    kb, ont, specs = load_full_workspace()
    held_kb, held_ont, held_specs = load_heldout_workspace()

    dev_res = evaluate_split(kb, ont, specs, load_dev_questions(), split_name="dev")
    held_res = evaluate_split(
        held_kb, held_ont, held_specs, load_heldout_questions(), split_name="heldout"
    )
    para_res = evaluate_split(kb, ont, specs, load_paraphrase_questions(), split_name="paraphrase")

    ablation_rows = run_ablation_matrix(
        kb, ont, specs, heldout_bundle=(held_kb, held_ont, held_specs)
    )
    stress_res = run_stress_suite(kb, ont, specs)
    export_eval_outputs(dev_res, held_res, para_res, ablation_rows, stress_res["scalability"])

    for sp in (dev_res, held_res, para_res):
        abs_str = f"{sp['abstention_recall'] * 100:5.1f}%" if sp["split"] != "paraphrase" else "  N/A "
        print(
            f"[{sp['split'].upper():10s}] N={sp['total_questions']:3d} "
            f"acc={sp['overall_accuracy'] * 100:5.2f}% "
            f"CI=[{sp['accuracy_ci_95'][0] * 100:4.1f},{sp['accuracy_ci_95'][1] * 100:4.1f}] "
            f"clause_F1={sp['clause_f1']:.3f} "
            f"abstain_rec={abs_str} "
            f"wrong_conf={sp['wrong_confident_rate'] * 100:4.2f}% "
            f"lat={sp['mean_latency_ms']:.2f}ms"
        )


if __name__ == "__main__":
    main()
