"""Central persistent + real-time synced application state container for FastAPI routes."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from clausio.api.auth import send_otp_email
from clausio.api.config import AuthConfig
from clausio.api.schemas import AppSettings, ScenarioFactInput
from clausio.api.storage import ClausioStorage
from clausio.api.sync import SyncBroker
from clausio.extract import (
    ExtractedItem,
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
from clausio.kb import (
    Atom,
    Fact,
    KBChangeEntry,
    KBStore,
    Num,
    Ontology,
    Rule,
    Str,
    induce_ontology_from_document,
    parse_program,
    parse_rule,
)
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
    """Persistent, SSE-synchronized workspace state shared across FastAPI routes."""

    def __init__(
        self,
        *,
        preload_corpus: bool = False,
        require_auth: bool = True,
        include_examples: bool | None = None,
        db_path: Path | str | None = None,
        email_sender: Callable[[str, str, str], None] | None = None,
        oauth_http_client: httpx.Client | None = None,
    ) -> None:
        self.require_auth = require_auth
        self.include_examples = (
            bool(preload_corpus) if include_examples is None else include_examples
        )
        self.auth_config = AuthConfig.from_env(
            db_path_override=Path(db_path)
            if isinstance(db_path, (Path, str)) and str(db_path) != ":memory:"
            else None
        )
        effective_db: Path | str = db_path if db_path is not None else self.auth_config.db_path
        self.storage = ClausioStorage(effective_db)
        self._custom_email_sender = email_sender
        self.oauth_http_client = oauth_http_client
        self.accepted_pack_path: Path | None = (
            ROOT / "rules" / "accepted_pack.rl" if db_path is None else None
        )

        self.ontology = Ontology.from_directory(
            ROOT / "ontology", include_examples=self.include_examples
        )
        self.patterns: list[PatternSpec]
        self.table_patterns: list[TablePatternSpec]
        self.patterns, self.table_patterns = load_patterns_from_directory(
            ROOT / "patterns", include_examples=self.include_examples
        )
        intents_path = ROOT / "patterns" / "intents.yaml"
        self.intent_specs: list[IntentSpec] = (
            load_intent_specs(intents_path) if intents_path.is_file() else []
        )
        self.kb = KBStore()
        if preload_corpus:
            for c in self.ontology.concepts.values():
                self.kb.concepts[c.id] = c

        self.documents: dict[str, Document] = {}
        self.extraction_reports: dict[str, ExtractionReport] = {}
        self.review_queue = ReviewQueue()
        self.sessions: dict[str, DialogueSession] = {}
        self.settings = AppSettings()
        self.eval_results: dict[str, Any] = {}
        self.eval_history: list[dict[str, Any]] = []

        stored_rev = int(self.storage.get_meta("sync_revision", 1) or 1)
        self.sync = SyncBroker(initial_revision=stored_rev)

        self._restore_from_storage()
        explicit_reset = bool(self.storage.get_meta("workspace_explicitly_reset", False))
        if preload_corpus and not self.documents and not explicit_reset:
            self._bootstrap_corpus()

    @property
    def has_custom_email_sender(self) -> bool:
        return self._custom_email_sender is not None

    def dispatch_otp_email(self, recipient: str, code: str, purpose: str) -> None:
        if self._custom_email_sender is not None:
            self._custom_email_sender(recipient, code, purpose)
            return
        send_otp_email(self.auth_config.smtp, recipient, code, purpose)

    def _restore_from_storage(self) -> None:
        """Reload persisted documents, KB state, review items, settings, and eval cache from SQLite."""
        saved_settings = self.storage.get_meta("settings")
        if isinstance(saved_settings, dict):
            self.settings = AppSettings.model_validate(saved_settings)

        saved_eval = self.storage.get_meta("eval_results")
        if isinstance(saved_eval, dict):
            self.eval_results = saved_eval
        saved_hist = self.storage.get_meta("eval_history")
        if isinstance(saved_hist, list):
            self.eval_history = saved_hist

        for doc_dict, ext_dict in self.storage.load_documents():
            doc = Document.model_validate(doc_dict)
            rep = ExtractionReport.model_validate(ext_dict)
            self.documents[doc.id] = doc
            self.extraction_reports[doc.id] = rep

        for item_dict in self.storage.load_review_items():
            it = ExtractedItem.model_validate(item_dict)
            self.review_queue.items[it.id] = it

        kb_snap = self.storage.load_kb_state()
        if kb_snap is not None:
            facts = [Fact.model_validate(f) for f in kb_snap.get("facts", [])]
            rules = [Rule.model_validate(r) for r in kb_snap.get("rules", [])]
            self.kb.load_bulk(facts=facts, rules=rules, actor="restore")
            self.kb.history = [KBChangeEntry.model_validate(h) for h in kb_snap.get("history", [])]
            self.kb.version = int(kb_snap.get("kb_version", 1))
            for f in self.kb.facts.values():
                if f.source.doc_id:
                    self.kb.doc_ids.add(f.source.doc_id)
            for r in self.kb.rules.values():
                if r.source.doc_id:
                    self.kb.doc_ids.add(r.source.doc_id)
            self._sync_active_concepts()

    def persist_kb_and_sync(
        self,
        kind: str,
        summary: str,
        *,
        route: str = "/",
        doc_id: str | None = None,
        actor_id: str | None = None,
        actor_role: str | None = None,
        broadcast: bool = True,
    ) -> dict[str, Any]:
        """Persist KB, review queue, and settings to SQLite and notify connected clients via SSE."""
        self.storage.save_kb_state(
            facts=[f.model_dump() for f in self.kb.facts.values()],
            rules=[r.model_dump() for r in self.kb.rules.values()],
            history=[h.model_dump() for h in self.kb.history[-200:]],
            kb_version=self.kb.version,
        )
        self.storage.save_review_items([it.model_dump() for it in self.review_queue.items.values()])
        self.storage.set_meta("settings", self.settings.model_dump())
        self.storage.append_activity(
            kind=kind,
            summary=summary,
            route=route,
            actor_id=actor_id,
            actor_role=actor_role,
            doc_id=doc_id,
        )
        if broadcast:
            ev = self.sync.publish(kind, summary, kb_version=self.kb.version)
            self.storage.set_meta("sync_revision", ev["revision"])
            return ev
        return {"revision": self.sync.revision, "kb_version": self.kb.version}

    def record_activity(
        self,
        kind: str,
        summary: str,
        route: str,
        *,
        doc_id: str | None = None,
        actor_id: str | None = None,
        actor_role: str | None = None,
        sync: bool = True,
    ) -> None:
        """Append activity record and optionally publish SSE sync notification."""
        self.storage.append_activity(
            kind=kind,
            summary=summary,
            route=route,
            actor_id=actor_id,
            actor_role=actor_role,
            doc_id=doc_id,
        )
        if sync:
            ev = self.sync.publish(kind, summary, kb_version=self.kb.version)
            self.storage.set_meta("sync_revision", ev["revision"])

    def reset_workspace(self, *, actor_id: str | None = None) -> None:
        """Clear loaded documents, facts, rules, and review items while retaining accounts."""
        self.kb = KBStore()
        self.documents.clear()
        self.extraction_reports.clear()
        self.review_queue = ReviewQueue()
        self.sessions.clear()
        self.storage.clear_documents()
        self.storage.clear_review_items()
        self.storage.set_meta("workspace_explicitly_reset", True)
        self.persist_kb_and_sync(
            "workspace",
            "Workspace reset to empty KB",
            route="/upload",
            actor_id=actor_id,
            actor_role="admin",
        )

    def load_sample_corpus(self, *, actor_id: str | None = None) -> dict[str, int]:
        """Reset current workspace and load the three bundled sample corpus documents."""
        self.kb = KBStore()
        self.documents.clear()
        self.extraction_reports.clear()
        self.review_queue = ReviewQueue()
        self.sessions.clear()
        self.storage.clear_documents()
        self.storage.clear_review_items()
        self.storage.set_meta("workspace_explicitly_reset", False)
        self._bootstrap_corpus()
        self.persist_kb_and_sync(
            "workspace",
            f"Loaded {len(self.documents)} sample corpus documents ({len(self.kb.rules)} rules)",
            route="/upload",
            actor_id=actor_id,
            actor_role="admin",
        )
        return {
            "documents": len(self.documents),
            "rules": len(self.kb.rules),
            "facts": len(self.kb.facts),
            "kb_version": self.kb.version,
        }

    def _bootstrap_corpus(self) -> None:
        """Load bundled sample documents and optional curated packs when Demo Mode boots or samples are loaded."""
        for c in self.ontology.concepts.values():
            self.kb.concepts[c.id] = c
        corpus_dir = ROOT / "data" / "corpus"
        if not corpus_dir.is_dir():
            return
        for fpath in sorted(corpus_dir.iterdir()):
            if fpath.is_file() and fpath.suffix.lower() in {".docx", ".pdf", ".txt", ".md"}:
                self.ingest_and_extract(fpath, doc_id=fpath.stem)

        rule_dirs = [ROOT / "rules"]
        if self.include_examples and (ROOT / "rules" / "examples").is_dir():
            rule_dirs.append(ROOT / "rules" / "examples")
        loaded_curated = 0
        for rdir in rule_dirs:
            if not rdir.is_dir():
                continue
            for rl_path in sorted(rdir.glob("*.rl")):
                r_list, f_list = parse_program(rl_path.read_text(encoding="utf-8"))
                loaded_curated += len(r_list)
                self.kb.load_bulk(facts=f_list, rules=r_list, actor="curated_rules")
        if loaded_curated:
            self.persist_kb_and_sync(
                "rule",
                f"Loaded {loaded_curated} curated rules",
                route="/rules",
            )

    def _sync_active_concepts(self) -> None:
        """Populate KBStore.concepts strictly from extracted facts/rules + matching ontology specs."""
        active_preds = {r.head.predicate for r in self.kb.rules.values()} | {
            f.predicate for f in self.kb.facts.values()
        }
        for r in self.kb.rules.values():
            for lit in r.body:
                atom = getattr(lit, "atom", None)
                if atom is not None:
                    active_preds.add(atom.predicate)
        for cid, c in self.ontology.concepts.items():
            if (c.predicate or cid) in active_preds and cid not in self.kb.concepts:
                self.kb.concepts[cid] = c

    def _harmonize_universal_arities(self, items: list[ExtractedItem]) -> None:
        """Prevent arity collisions when universal auto-induced predicates match existing KB predicates."""
        known_arity: dict[str, int] = {}
        for f in self.kb.facts.values():
            known_arity[f.predicate] = len(f.args)
        for r in self.kb.rules.values():
            known_arity.setdefault(r.head.predicate, len(r.head.args))
            for lit in r.body:
                atom = getattr(lit, "atom", None)
                if atom is not None:
                    known_arity.setdefault(atom.predicate, len(atom.args))

        for it in items:
            if it.rule is None or not (it.id.startswith("RU_") or it.id.startswith("RG_")):
                continue
            r = it.rule
            exp_h = known_arity.get(r.head.predicate)
            if exp_h is not None and exp_h != len(r.head.args):
                r.head.predicate = f"{r.head.predicate}_rule"
            known_arity.setdefault(r.head.predicate, len(r.head.args))
            for lit in r.body:
                atom = getattr(lit, "atom", None)
                if atom is None:
                    continue
                exp_b = known_arity.get(atom.predicate)
                if exp_b is not None and exp_b != len(atom.args):
                    atom.predicate = f"{atom.predicate}_cond"
                known_arity.setdefault(atom.predicate, len(atom.args))

    def ingest_and_extract(
        self,
        path: Path,
        doc_id: str | None = None,
        *,
        uploaded_by: str | None = None,
    ) -> tuple[Document, ExtractionReport]:
        """Ingest a document, extract knowledge items, persist to SQLite, and push SSE sync."""
        doc = ingest_file(path, doc_id=doc_id)
        self.documents[doc.id] = doc
        report = extract_document(doc, self.patterns, self.ontology, self.table_patterns)
        self._harmonize_universal_arities(report.items)
        self.extraction_reports[doc.id] = report
        for item in report.items:
            self.review_queue.items[item.id] = item
        populate_kb_from_items(self.kb, report.items)
        # Apply accepted user rule pack (saved from Rule Studio reviews) on re-ingest
        if self.accepted_pack_path is not None and self.accepted_pack_path.is_file():
            r_acc, f_acc = parse_program(self.accepted_pack_path.read_text(encoding="utf-8"))
            if r_acc or f_acc:
                self.kb.load_bulk(facts=f_acc, rules=r_acc, actor="accepted_pack")

        # Enqueue every unmatched normative clause with a deterministic draft rule suggestion
        for uc in report.coverage.unmatched_ranked:
            if uc.importance_score > 0 and uc.suggested_dsl:
                draft_id = f"DRAFT_{doc.id}_{re.sub(r'[^A-Za-z0-9_]', '_', uc.clause_id)}"
                try:
                    draft_rule = parse_rule(uc.suggested_dsl)
                except Exception:
                    continue
                self.review_queue.items[draft_id] = ExtractedItem(
                    id=draft_id,
                    item_type="rule",
                    rule=draft_rule,
                    pattern_id="universal_draft",
                    clause_id=uc.clause_id,
                    confidence=0.45,
                    status="pending",
                    suggested_dsl=uc.suggested_dsl,
                )

        induce_ontology_from_document(
            doc,
            self.kb,
            existing_concepts=self.ontology.concepts if self.include_examples else None,
        )
        self._sync_active_concepts()
        self.sessions.clear()
        self.storage.save_document(doc.id, doc.model_dump(), report.model_dump(), uploaded_by)
        cov = round(report.coverage.clause_coverage_pct, 1)
        self.persist_kb_and_sync(
            "upload",
            f"Ingested {doc.id} ({len(doc.clauses)} clauses, {cov}% coverage)",
            route="/kb",
            doc_id=doc.id,
            actor_id=uploaded_by,
            actor_role="admin",
        )
        return doc, report

    def delete_document(self, doc_id: str, *, actor_id: str | None = None) -> bool:
        """Delete document and its provenance-linked facts/rules/review items, then sync."""
        if doc_id not in self.documents:
            return False
        self.documents.pop(doc_id, None)
        self.extraction_reports.pop(doc_id, None)
        self.storage.delete_document(doc_id)

        for fid in [k for k, f in self.kb.facts.items() if f.source.doc_id == doc_id]:
            self.kb.delete_fact(fid, actor="admin")
        for rid in [k for k, r in self.kb.rules.items() if r.source.doc_id == doc_id]:
            self.kb.delete_rule(rid, actor="admin")
        for iid in [
            k
            for k, it in self.review_queue.items.items()
            if (it.rule and it.rule.source.doc_id == doc_id)
            or (it.fact and it.fact.source.doc_id == doc_id)
        ]:
            del self.review_queue.items[iid]
        self.storage.clear_review_items()
        self.sessions.clear()
        self.persist_kb_and_sync(
            "upload",
            f"Removed document {doc_id}",
            route="/upload",
            doc_id=doc_id,
            actor_id=actor_id,
            actor_role="admin",
        )
        return True

    def active_ontology(self) -> Ontology:
        """Return an Ontology scoped strictly to concepts present in the live KBStore."""
        return Ontology(concepts=list(self.kb.concepts.values()))

    def engine(self) -> Engine:
        """Return an Inference Engine bound strictly to current KB and live active Ontology."""
        return Engine(self.kb, ontology=self.active_ontology())

    def get_session(self, session_key: str) -> DialogueSession:
        """Get or create a DialogueSession scoped cleanly per user/session key."""
        sess = self.sessions.get(session_key)
        if sess is None:
            sess = DialogueSession(
                ontology=self.active_ontology(),
                intent_specs=self.intent_specs,
                kb=self.kb,
                use_fuzzy=self.settings.use_fuzzy,
                allow_clarification=self.settings.allow_clarification,
            )
            self.sessions[session_key] = sess
        else:
            sess.ontology = self.active_ontology()
            sess.use_fuzzy = self.settings.use_fuzzy
            sess.allow_clarification = self.settings.allow_clarification
        return sess

    def save_eval_cache(self, result: dict[str, Any]) -> None:
        """Persist latest evaluation run metrics & history to SQLite and broadcast sync."""
        self.eval_results = result
        self.eval_history.append(
            {
                "run": len(self.eval_history) + 1,
                "timestamp": time.time(),
                "overall_accuracy": result.get("overall_accuracy", 0.0),
                "abstention_rate": result.get("abstention_rate_on_unanswerable", 0.0),
                "mean_latency_ms": result.get("mean_latency_ms", 0.0),
            }
        )
        self.eval_history = self.eval_history[-25:]
        result["history"] = list(self.eval_history[-10:])
        self.storage.set_meta("eval_results", result)
        self.storage.set_meta("eval_history", self.eval_history)
        self.record_activity(
            "eval",
            f"Evaluation completed ({round(float(result.get('overall_accuracy', 0)) * 100, 1)}%)",
            "/eval",
            actor_role="admin",
            sync=True,
        )


def load_json_safe(text: str) -> Any:
    return json.loads(text)
