export interface Provenance {
  doc_id: string
  page: number
  clause_id: string
  span_text: string
}

export interface CrossRef {
  target_clause_id: string
  raw_text: string
  relation_hint: string
  resolved: boolean
  target_exists: boolean
  external_doc_hint?: string | null
}

export interface Clause {
  id: string
  label: string
  title?: string | null
  text: string
  raw_text: string
  page: number
  level: number
  parent_id?: string | null
  children: string[]
  section_title?: string | null
  kind: 'heading' | 'clause' | 'bullet' | 'paragraph'
  cross_refs: CrossRef[]
  table_ids: string[]
}

export interface DocTable {
  id: string
  title?: string | null
  headers: string[]
  rows: string[][]
  page: number
  clause_id?: string | null
}

export interface DocumentSummary {
  id: string
  title: string
  pages: number
  clauses_count: number
  tables_count: number
  warnings_count: number
}

export interface DocumentDetail {
  id: string
  title: string
  source_path: string
  pages: number
  clauses: Clause[]
  tables: DocTable[]
  warnings: { page?: number | null; code: string; message: string }[]
}

export interface Term {
  term_type: 'atom' | 'var' | 'num' | 'str' | 'compound'
  value?: string | number
  name?: string
  unit?: string | null
  functor?: string
  args?: Term[]
}

export interface Fact {
  id: string
  predicate: string
  args: Term[]
  truth: 'true' | 'false' | 'unknown'
  source: Provenance
  confidence: number
  askable: boolean
  origin: string
}

export interface Rule {
  id: string
  head: { predicate: string; args: Term[] }
  body: Record<string, unknown>[]
  priority: number
  exception_of?: string | null
  source: Provenance
  kind: 'strict' | 'defeasible'
  origin: string
}

export interface Concept {
  id: string
  label: string
  synonyms: string[]
  parents: string[]
  unit?: string | null
  value_type: string
  predicate?: string | null
  askable: boolean
}

export interface KBChangeEntry {
  version: number
  timestamp: string
  actor: string
  action: string
  item_id: string
  summary: string
}

export interface KBView {
  version: number
  doc_ids: string[]
  facts: Fact[]
  rules: Rule[]
  concepts: Concept[]
  history: KBChangeEntry[]
}

export interface ProofNode {
  goal: string
  status: 'proved' | 'fact' | 'builtin' | 'naf' | 'defeated' | 'failed'
  rule_id?: string | null
  rule_priority?: number | null
  bindings: Record<string, string>
  source?: Provenance | null
  children: ProofNode[]
  defeated_by: string[]
  note: string
}

export interface ConfidenceScore {
  score: number
  band: 'High' | 'Medium' | 'Low'
  breakdown: Record<string, number>
}

export interface AnswerCard {
  verdict: 'yes' | 'no' | 'value' | 'conflict' | 'need_info' | 'abstain'
  one_line_answer: string
  step_by_step_reasoning: string[]
  citations: Provenance[]
  applicable_exceptions: string[]
  assumptions_made: string[]
  alternatives_considered: string[]
  confidence: ConfidenceScore
  abstained: boolean
  missing_facts_prompt?: string | null
  understood_summary: Record<string, unknown>
  proof_trees: ProofNode[]
  llm_rephrased?: string | null
  llm_label: string
}

export interface RuleWhyNotSibling {
  rule_id: string
  clause_id: string
  doc_id: string
  priority: number
  status: 'fired' | 'defeated' | 'failed_premise' | 'other'
  failing_premise?: string | null
  defeated_by?: string | null
  explanation: string
  dsl_text: string
}

export interface RuleWhyNotResponse {
  rule_id: string
  goal_predicate: string
  clause_id: string
  doc_id: string
  status: 'fired' | 'defeated' | 'failed_premise' | 'other'
  failing_premise?: string | null
  defeated_by?: string | null
  explanation: string
  dsl_text: string
  siblings: RuleWhyNotSibling[]
}

export interface TeachRuleResponse {
  version: number
  rules_added: string[]
  validation: { valid: boolean; errors: { message: string }[]; warnings: { message: string }[] }
  before_card: AnswerCard
  after_card: AnswerCard
  changed: boolean
}

export interface AskResponse {
  session_id: string
  answer_card: AnswerCard
  needs_clarification: boolean
  clarification_question?: string | null
  clarification_options: string[]
  session_facts: Fact[]
  query_text: string
  turn_id?: string | null
}

export interface ExtractedItem {
  id: string
  item_type: 'fact' | 'rule'
  fact?: Fact | null
  rule?: Rule | null
  pattern_id: string
  clause_id: string
  confidence: number
  status: 'pending' | 'accepted' | 'rejected' | 'edited'
  suggested_dsl?: string | null
}

export interface ExtractionReport {
  doc_id: string
  total_clauses: number
  matched_clauses: number
  table_items_count: number
  facts_count: number
  rules_count: number
  items: ExtractedItem[]
  coverage: {
    total_clauses: number
    evaluable_clauses: number
    knowledge_producing_clauses: number
    clause_coverage_pct: number
    unmatched_ranked: {
      clause_id: string
      page: number
      text: string
      importance_score: number
      reasons: string[]
      suggested_dsl?: string | null
    }[]
  }
}

export interface ConsistencyIssue {
  severity: 'critical' | 'high' | 'medium' | 'low'
  category: string
  rule_ids: string[]
  message: string
  sources: Provenance[]
}

export interface ConsistencyReport {
  consistent: boolean
  issues: ConsistencyIssue[]
  stats: Record<string, number>
}

export interface CounterfactualResult {
  goal: string
  original_answer: string
  flipped_answer: string
  changes: {
    fact_id: string
    predicate: string
    old_value: string
    new_value: string
    delta?: number | null
  }[]
  distance: number
}

export interface WhatIfResponse {
  answer: string
  solutions: Record<string, string>[]
  proofs: ProofNode[]
  defeated: string[]
  conflicts: string[]
  counterfactual?: CounterfactualResult | null
}

export interface RequirementResult {
  goal: string
  target_predicate: string
  feasible: boolean
  min_value?: number | null
  max_value?: number | null
  binding_constraints: string[]
  supporting_clauses: Provenance[]
}

export interface SplitSummary {
  split: string
  total_questions: number
  overall_accuracy: number
  accuracy_ci_95: [number, number]
  clause_f1: number
  clause_f1_ci_95?: [number, number]
  abstention_recall: number
  wrong_confident_rate: number
  mean_latency_ms: number
}

export interface EvalResults {
  evaluated?: boolean
  scorer?: string
  total_questions: number
  overall_accuracy: number
  accuracy_ci_95?: [number, number]
  clause_f1?: number
  abstention_rate_on_unanswerable: number
  wrong_confident_rate?: number
  mean_latency_ms: number
  splits?: Record<string, SplitSummary>
  categories: {
    category: string
    total: number
    passed: number
    accuracy: number
    mean_latency_ms: number
  }[]
  failures: {
    id: string
    category: string
    question: string
    expected_verdict: string
    actual_verdict: string
    actual_answer: string
    reason?: string
  }[]
  ablation?: {
    code: string
    short: string
    label: string
    accuracy: number
    delta: number
    clause_f1?: number
    heldout_accuracy?: number
    paraphrase_accuracy?: number
    wrong_confident_rate: number
    mean_latency_ms?: number
  }[]
  scalability?: {
    rules: number
    build_ms: number
    query_ms: number
    peak_mb: number
  }[]
  history?: {
    run: number
    timestamp: number
    overall_accuracy: number
    abstention_rate: number
    mean_latency_ms: number
  }[]
  llm_enabled: boolean
}

export interface ActivityEvent {
  id: string
  kind: string
  summary: string
  route: string
  doc_id?: string | null
  timestamp: number
}

export interface AppSettings {
  abstention_threshold: number
  use_fuzzy: boolean
  allow_clarification: boolean
  llm: {
    enabled: boolean
    base_url: string
    model: string
    timeout_seconds: number
  }
}

export type UserRole = 'admin' | 'user'

export interface AuthUser {
  id: string
  email: string
  name: string
  role: UserRole
  email_verified: boolean
  avatar_url?: string | null
  created_at: number
  oauth_providers?: string[]
}

export interface AuthProvidersStatus {
  smtp_configured: boolean
  google_configured: boolean
  github_configured: boolean
}

export interface AuthStatus {
  demo_mode?: boolean
  require_auth?: boolean
  authenticated: boolean
  bootstrap_admin_required: boolean
  user: AuthUser | null
  providers: AuthProvidersStatus
  workspace_revision: number
  kb_version: number
}

export interface QAHistoryItem {
  id: string
  user_id: string
  session_id: string
  question: string
  verdict: string
  confidence: number
  answer_card: AnswerCard
  query_text: string
  bookmarked: boolean
  created_at: number
}

export interface AskableConcept {
  id: string
  label: string
  askable: boolean
  value_type: string
  unit?: string | null
  predicate?: string | null
  synonyms: string[]
  active: boolean
}

export interface AskableSummary {
  version: number
  documents_count: number
  rules_count: number
  facts_count: number
  sync_revision: number
  active_goal_predicates: string[]
  askable_concepts: AskableConcept[]
}

export interface SyncEventPayload {
  event: string
  revision: number
  kb_version: number
  kind: string
  summary: string
  timestamp: number
}
