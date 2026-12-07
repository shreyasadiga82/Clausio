"""Central application state container for FastAPI routes."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from clausio.api.schemas import AppSettings, ScenarioFactInput
from clausio.extract import (
    ExtractionReport,
    PatternSpec,
    ReviewQueue,
    TablePatternSpec,
    extract_document,
    load_patterns_from_directory,
    populate_kb_from_items,
)
from clausio.infer import Engine
from clausio.ingest import Document, ingest_file
from clausio.kb import Atom, Fact, KBStore, Num, Ontology, Str, parse_program
from clausio.question import DialogueSession, IntentSpec, load_intent_specs

ROOT = Path(__file__).resolve().parents[3]


def scenario_inputs_to_facts(inputs: list[ScenarioFactInput]) -> list[Fact]:
    """Convert API ScenarioFactInput objects into KB Fact instances."""
    facts: list[Fact] = []
    for idx, inp in enumerate(inputs):
        if isinstance(inp.value, bool):
            facts.append(
                Fact(
                    id=f"ui_f_{idx}",
                    predicate=inp.predicate,
                    args=[Atom(inp.subject)],
                    truth="true" if inp.value else "false",
                    askable=True,
                    origin="user",
                )
            )
        elif inp.value is None:
            facts.append(
                Fact(
                    id=f"ui_f_{idx}",
                    predicate=inp.predicate,
                    args=[Atom(inp.subject)],
                    truth="true",
                    askable=True,
                    origin="user",
                )
            )
        elif isinstance(inp.value, (int, float)):
            facts.append(
                Fact(
                    id=f"ui_f_{idx}",
                    predicate=inp.predicate,
                    args=[Atom(inp.subject), Num(float(inp.value), inp.unit)],
                    truth="true",
                    askable=True,
                    origin="user",
                )
            )
        else:
            facts.append(
                Fact(
                    id=f"ui_f_{idx}",
                    predicate=inp.predicate,
                    args=[
                        Atom(inp.subject),
                        Atom(inp.value.lower()) if " " not in inp.value else Str(inp.value),
                    ],
                    truth="true",
                    askable=True,
                    origin="user",
                )
            )
    return facts


class AppState:
    """In-memory workspace state shared across FastAPI routes."""

    def __init__(self, *, preload_corpus: bool = True) -> None:
        self.ontology = Ontology.from_directory(ROOT / "ontology")
        self.patterns: list[PatternSpec]
        self.table_patterns: list[TablePatternSpec]
        self.patterns, self.table_patterns = load_patterns_from_directory(ROOT / "patterns")
        intents_path = ROOT / "patterns" / "intents.yaml"
        self.intent_specs: list[IntentSpec] = (
            load_intent_specs(intents_path) if intents_path.is_file() else []
        )
        self.kb = KBStore()
        for c in self.ontology.concepts.values():
            self.kb.concepts[c.id] = c

        self.documents: dict[str, Document] = {}
        self.extraction_reports: dict[str, ExtractionReport] = {}
        self.review_queue = ReviewQueue()
        self.sessions: dict[str, DialogueSession] = {}
        self.settings = AppSettings()
        self.eval_results: dict[str, Any] = {}
        self.eval_history: list[dict[str, Any]] = []
        self.activity: list[dict[str, Any]] = []
        self._load_initial_eval_history()

        if preload_corpus:
            self._bootstrap_corpus()

    def _load_initial_eval_history(self) -> None:
        import json

        saved = ROOT / "eval" / "reports" / "results.json"
        if saved.is_file():
            try:
                data = json.loads(saved.read_text(encoding="utf-8"))
                self.eval_history.append(
                    {
                        "run": 1,
                        "timestamp": time.time(),
                        "overall_accuracy": data.get("overall_accuracy", 0.0),
                        "abstention_rate": data.get("abstention_rate_on_unanswerable", 0.0),
                        "mean_latency_ms": data.get("mean_latency_ms", 0.0),
                    }
                )
            except Exception:
                pass

    def record_activity(
        self,
        kind: str,
        summary: str,
        route: str,
        *,
        doc_id: str | None = None,
    ) -> None:
        """Append a live workspace event for the dashboard activity stream."""
        self.activity.append(
            {
                "id": f"act_{len(self.activity) + 1}",
                "kind": kind,
                "summary": summary,
                "route": route,
                "doc_id": doc_id,
                "timestamp": time.time(),
            }
        )
        if len(self.activity) > 100:
            self.activity = self.activity[-100:]

    def reset_workspace(self) -> None:
        """Clear loaded documents, facts, rules, and review items while retaining ontology."""
        self.kb = KBStore()
        for c in self.ontology.concepts.values():
            self.kb.concepts[c.id] = c
        self.documents.clear()
        self.extraction_reports.clear()
        self.review_queue = ReviewQueue()
        self.sessions.clear()
        self.record_activity("workspace", "Workspace reset to empty KB", "/upload")

    def _bootstrap_corpus(self) -> None:
        corpus_dir = ROOT / "data" / "corpus"
        if not corpus_dir.is_dir():
            return
        for fname in [
            "academic_regulations.docx",
            "scholarship_fee_policy.pdf",
            "lab_hostel_conduct_policy.docx",
        ]:
            fpath = corpus_dir / fname
            if fpath.is_file():
                self.ingest_and_extract(fpath, doc_id=fpath.stem)

        # Load any curated rules from rules/*.rl
        rules_dir = ROOT / "rules"
        if rules_dir.is_dir():
            loaded_curated = 0
            for rl_path in sorted(rules_dir.glob("*.rl")):
                r_list, f_list = parse_program(rl_path.read_text(encoding="utf-8"))
                loaded_curated += len(r_list)
                self.kb.load_bulk(facts=f_list, rules=r_list, actor="curated_rules")
            if loaded_curated:
                self.record_activity(
                    "rule",
                    f"Loaded {loaded_curated} curated bridge rules",
                    "/rules",
                )

    def ingest_and_extract(
        self, path: Path, doc_id: str | None = None
    ) -> tuple[Document, ExtractionReport]:
        """Ingest a document, extract knowledge items, update KBStore and ReviewQueue."""
        doc = ingest_file(path, doc_id=doc_id)
        self.documents[doc.id] = doc
        report = extract_document(doc, self.patterns, self.ontology, self.table_patterns)
        self.extraction_reports[doc.id] = report
        for item in report.items:
            self.review_queue.items[item.id] = item
        populate_kb_from_items(self.kb, report.items)
        # Reset sessions' tries when new knowledge arrives
        self.sessions.clear()
        cov = round(report.coverage.clause_coverage_pct, 1)
        self.record_activity(
            "upload",
            f"Ingested {doc.id} ({len(doc.clauses)} clauses, {cov}% coverage)",
            "/kb",
            doc_id=doc.id,
        )
        return doc, report

    def engine(self) -> Engine:
        """Return an Inference Engine bound to current KB and Ontology."""
        return Engine(self.kb, ontology=self.ontology)

    def get_session(self, session_id: str) -> DialogueSession:
        """Get or create a DialogueSession configured with current settings."""
        sess = self.sessions.get(session_id)
        if sess is None:
            sess = DialogueSession(
                ontology=self.ontology,
                intent_specs=self.intent_specs,
                kb=self.kb,
                use_fuzzy=self.settings.use_fuzzy,
                allow_clarification=self.settings.allow_clarification,
            )
            self.sessions[session_id] = sess
        else:
            sess.use_fuzzy = self.settings.use_fuzzy
            sess.allow_clarification = self.settings.allow_clarification
        return sess
