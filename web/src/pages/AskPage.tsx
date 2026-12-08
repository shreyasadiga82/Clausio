import { motion, useReducedMotion } from 'framer-motion'
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Copy,
  Download,
  FileText,
  HelpCircle,
  PanelRightClose,
  PanelRightOpen,
  Paperclip,
  Send,
  ShieldAlert,
  Sparkles,
  Star,
  Trash2,
  X,
  XCircle,
} from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { api } from '../api/client'
import type { RouteKey } from '../components/CommandPalette'
import { ProofTreeView } from '../components/ProofTreeView'
import { CodeBlock } from '../components/ui/DataDisplay'
import { HoverCard, Popover, Skeleton } from '../components/ui/Overlays'
import {
  Badge,
  Button,
  Input,
  SegmentedControl,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
  Textarea,
} from '../components/ui/Primitives'
import { useClausio } from '../context/ClausioContext'
import type { AnswerCard, AskResponse, Fact, TeachRuleResponse } from '../types/clausio'

type AskModeChip = 'auto' | 'lookup' | 'what_if' | 'why' | 'why_not' | 'requirement'

interface Turn {
  id: string
  question: string
  response: AskResponse
}

function verdictMeta(verdict: AnswerCard['verdict']): {
  label: string
  tone: 'success' | 'danger' | 'accent' | 'warning' | 'neutral'
} {
  switch (verdict) {
    case 'yes':
      return { label: 'Eligible / Yes', tone: 'success' }
    case 'no':
      return { label: 'Not Eligible / No', tone: 'danger' }
    case 'conflict':
      return { label: 'Conflict Detected', tone: 'warning' }
    case 'need_info':
      return { label: 'Clarification Needed', tone: 'warning' }
    case 'abstain':
      return { label: 'Not Found in Document', tone: 'neutral' }
    default:
      return { label: 'Verified Value', tone: 'accent' }
  }
}

export function AskPage({
  prefillQuestion,
  onClearPrefill,
  onNavigate,
}: {
  prefillQuestion?: string
  onClearPrefill?: () => void
  onNavigate: (r: RouteKey) => void
}) {
  const {
    isAdmin,
    kb,
    askableSummary,
    documents,
    selectedDocId,
    openSourceViewer,
    pushToast,
    refreshWorkspace,
  } = useClausio()
  const [sessionId, setSessionId] = useState('default')
  const [mode, setMode] = useState<AskModeChip>('auto')
  const [input, setInput] = useState('')
  const [turns, setTurns] = useState<Turn[]>([])
  const [loading, setLoading] = useState(false)
  const [inspectorOpen, setInspectorOpen] = useState(true)
  const [inspectorTab, setInspectorTab] = useState('understood')
  const [activeTurnId, setActiveTurnId] = useState<string | null>(null)
  const [sessionFacts, setSessionFacts] = useState<Fact[]>([])
  const [attachedFacts, setAttachedFacts] = useState<{ predicate: string; value: string }[]>([])
  const [newFactPred, setNewFactPred] = useState('')
  const [newFactVal, setNewFactVal] = useState('')
  const [expandedExceptions, setExpandedExceptions] = useState<Record<string, boolean>>({})
  const [clarValues, setClarValues] = useState<Record<string, string>>({})
  const [teachOpen, setTeachOpen] = useState(false)
  const [teachDsl, setTeachDsl] = useState('')
  const [teachQuestion, setTeachQuestion] = useState('')
  const [teachLoading, setTeachLoading] = useState(false)
  const [teachDiff, setTeachDiff] = useState<TeachRuleResponse | null>(null)
  const [teachError, setTeachError] = useState<string | null>(null)
  const lastPrefillRef = useRef<string>('')
  const reduced = useReducedMotion()

  const askableConcepts = (kb?.concepts ?? askableSummary?.askable_concepts ?? []).filter((c) => c.askable)
  const [starredIds, setStarredIds] = useState<Record<string, boolean>>({})

  const suggestedPrompts = (
    kb?.rules.map((r) => r.head.predicate) ??
    askableSummary?.active_goal_predicates ??
    []
  )
    .filter((v, i, arr) => arr.indexOf(v) === i)
    .slice(0, 4)
    .map((pred) => {
      const label =
        (kb?.concepts ?? askableSummary?.askable_concepts ?? []).find(
          (c) => (c.predicate || c.id) === pred,
        )?.label || pred.replace(/_/g, ' ')
      return `What are the rules for ${label.toLowerCase()}?`
    })

  const submitQuestion = async (rawQ: string) => {
    const trimmed = rawQ.trim()
    if (!trimmed) return
    setLoading(true)
    const prefix =
      mode === 'why' && !trimmed.toLowerCase().startsWith('why')
        ? `Why ${trimmed}`
        : mode === 'why_not' && !trimmed.toLowerCase().startsWith('why')
          ? `Why not ${trimmed}`
          : mode === 'what_if' && !trimmed.toLowerCase().startsWith('what if')
            ? `What if ${trimmed}`
            : mode === 'requirement' && !trimmed.toLowerCase().startsWith('what')
              ? `What do I need for ${trimmed}`
              : trimmed

    const extraNote =
      attachedFacts.length > 0 && !trimmed.startsWith('?-')
        ? ` with ${attachedFacts.map((f) => `${f.predicate.replace(/_/g, ' ')} ${f.value}`).join(' and ')}`
        : ''

    try {
      const res = await api.ask(`${prefix}${extraNote}`, sessionId)
      const id = `t_${Date.now()}`
      setTurns((prev) => [...prev, { id, question: trimmed, response: res }])
      setActiveTurnId(id)
      setSessionFacts(res.session_facts || [])
      setInput('')
      void refreshWorkspace()
    } catch (e) {
      pushToast({
        title: 'Query failed',
        description: e instanceof Error ? e.message : 'Unable to evaluate question',
        variant: 'danger',
      })
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    const q = prefillQuestion?.trim() || ''
    if (!q || lastPrefillRef.current === q) return
    lastPrefillRef.current = q
    onClearPrefill?.()
    void submitQuestion(q)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [prefillQuestion])

  const activeTurn = turns.find((t) => t.id === activeTurnId) || turns[turns.length - 1] || null
  const activeCard = activeTurn?.response.answer_card || null

  return (
    <div className="flex flex-col gap-5 lg:flex-row">
      {/* Main Conversation Column */}
      <div className="mx-auto flex min-w-0 flex-1 max-w-[880px] flex-col gap-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h1 className="text-[20px] font-semibold tracking-[-0.02em] text-[var(--text-1)]">
              Ask &amp; Verify
            </h1>
            <p className="text-[12px] text-[var(--text-3)]">
              Scope: {selectedDocId === 'all' ? 'All workspace documents' : selectedDocId} · Deterministic proof-backed QA
            </p>
          </div>
          <div className="flex items-center gap-2">
            <Button
              size="sm"
              variant="ghost"
              onClick={() => {
                lastPrefillRef.current = ''
                setSessionId(`s_${Date.now()}`)
                setTurns([])
                setSessionFacts([])
                setAttachedFacts([])
                setActiveTurnId(null)
              }}
            >
              <Trash2 className="h-3.5 w-3.5" /> New session
            </Button>
            <Button
              size="sm"
              variant="secondary"
              onClick={() => setInspectorOpen((v) => !v)}
            >
              {inspectorOpen ? (
                <PanelRightClose className="h-3.5 w-3.5" />
              ) : (
                <PanelRightOpen className="h-3.5 w-3.5" />
              )}
              Inspector
            </Button>
          </div>
        </div>

        {/* Turn History */}
        <div className="space-y-4">
          {turns.length === 0 && !loading && (
            <div className="surface-card p-6">
              <div className="flex items-center gap-2 text-[13px] font-medium text-[var(--text-1)]">
                <Sparkles className="h-4 w-4 text-[var(--accent)]" />
                Ask a natural question or run a typed query (`?- exam_eligible(me, Out).`)
              </div>
              <p className="mt-1 text-[12px] text-[var(--text-2)]">
                Every non-abstained response displays its formal rule steps, bound values, confidence breakdown, and clickable source clause citations.
              </p>
              <div className="mt-4 flex flex-wrap gap-2">
                {suggestedPrompts.length > 0 ? (
                  suggestedPrompts.map((sample) => (
                    <button
                      key={sample}
                      type="button"
                      onClick={() => void submitQuestion(sample)}
                      className="rounded-[10px] border border-[var(--border)] bg-[var(--surface-2)] px-3 py-1.5 text-left text-[12px] text-[var(--text-2)] hover:border-[var(--border-strong)] hover:text-[var(--text-1)] cursor-pointer"
                    >
                      {sample}
                    </button>
                  ))
                ) : (
                  <p className="text-[12px] text-[var(--text-3)]">
                    {documents.length === 0
                      ? 'No documents loaded yet. Ask an administrator to upload policy documents.'
                      : 'Type any regulatory question or querylang expression below to begin reasoning.'}
                  </p>
                )}
              </div>
            </div>
          )}

          {turns.map((turn) => {
            const c = turn.response.answer_card
            const vm = verdictMeta(c.verdict)
            const excOpen = Boolean(expandedExceptions[turn.id])

            return (
              <motion.div
                key={turn.id}
                initial={reduced ? false : { opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.2, ease: [0.22, 1, 0.36, 1] }}
                onClick={() => setActiveTurnId(turn.id)}
                className="space-y-3"
              >
                {/* User bubble */}
                <div className="flex justify-end">
                  <div className="max-w-[82%] rounded-[14px] border border-[var(--accent)]/25 bg-[var(--accent-soft)] px-4 py-2.5 text-[13px] text-[var(--text-1)]">
                    {turn.question}
                  </div>
                </div>

                {/* Structured AnswerCard */}
                <div
                  className={`surface-card-3d p-5 space-y-4 ${
                    activeTurn?.id === turn.id ? 'border-[var(--border-strong)]' : ''
                  }`}
                >
                  {/* 1. Verdict Header + Confidence */}
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <motion.div
                      initial={reduced ? false : { scale: 0.92, opacity: 0 }}
                      animate={{ scale: 1, opacity: 1 }}
                      transition={{ type: 'spring', stiffness: 380, damping: 24 }}
                      className="flex items-center gap-2.5"
                    >
                      {c.verdict === 'yes' || c.verdict === 'value' ? (
                        <CheckCircle2 className="h-5 w-5 text-[var(--success)]" />
                      ) : c.verdict === 'no' ? (
                        <XCircle className="h-5 w-5 text-[var(--danger)]" />
                      ) : c.verdict === 'conflict' || c.verdict === 'need_info' ? (
                        <AlertTriangle className="h-5 w-5 text-[var(--warning)]" />
                      ) : (
                        <HelpCircle className="h-5 w-5 text-[var(--text-3)]" />
                      )}
                      <span className="text-[16px] font-semibold tracking-[-0.02em] text-[var(--text-1)]">
                        {vm.label}
                      </span>
                    </motion.div>

                    <Badge
                      tone={
                        c.confidence.band === 'High'
                          ? 'success'
                          : c.confidence.band === 'Medium'
                            ? 'warning'
                            : 'danger'
                      }
                      mono
                    >
                      {c.confidence.band} · {(c.confidence.score * 100).toFixed(0)}%
                    </Badge>
                  </div>

                  {/* 2. Plain one-line answer */}
                  <p className="text-[14px] font-medium text-[var(--text-1)]">{c.one_line_answer}</p>

                  {/* Clarification inline form for missing facts */}
                  {c.verdict === 'need_info' && (
                    <div className="rounded-[12px] border border-[var(--warning)]/35 bg-[var(--warning-soft)] p-3.5 space-y-2.5">
                      <div className="text-[12px] font-medium text-[var(--warning)]">
                        {c.missing_facts_prompt || 'Provide missing parameters to complete evaluation:'}
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        <Input
                          value={clarValues[turn.id] || ''}
                          onChange={(e) =>
                            setClarValues((prev) => ({ ...prev, [turn.id]: e.target.value }))
                          }
                          placeholder="e.g. my attendance is 76% and medical leave is approved"
                          className="max-w-sm"
                        />
                        <Button
                          size="sm"
                          variant="primary"
                          onClick={() => {
                            const extra = (clarValues[turn.id] || '').trim()
                            if (extra) void submitQuestion(extra)
                          }}
                        >
                          Submit Details
                        </Button>
                      </div>
                    </div>
                  )}

                  {/* Abstention calm box */}
                  {c.verdict === 'abstain' && (
                    <div className="flex flex-wrap items-center justify-between gap-3 rounded-[12px] border border-[var(--border)] bg-[var(--surface-2)] p-3.5 text-[12px] text-[var(--text-2)]">
                      <span>
                        No grounded rule or clause matched this query cleanly — Clausio abstains rather than guessing.
                      </span>
                      {isAdmin && (
                        <Button size="sm" variant="secondary" onClick={() => onNavigate('rules')}>
                          Add a rule
                        </Button>
                      )}
                    </div>
                  )}

                  {/* 3. Reasoning steps & clickable citation hover cards */}
                  {c.step_by_step_reasoning.length > 0 && (
                    <div className="space-y-1.5">
                      <div className="text-[11px] font-semibold uppercase tracking-wide text-[var(--text-3)]">
                        Reasoning Steps
                      </div>
                      <ol className="space-y-1.5">
                        {c.step_by_step_reasoning.map((step, i) => (
                          <li
                            key={`${i}-${step.slice(0, 24)}`}
                            className="flex items-start gap-2 rounded-[10px] border border-[var(--border)] bg-[var(--surface-2)] px-3 py-2 text-[12px]"
                          >
                            <span className="font-mono text-[var(--accent)]">{i + 1}.</span>
                            <span className="text-[var(--text-1)]">{step}</span>
                          </li>
                        ))}
                      </ol>
                    </div>
                  )}

                  {c.citations.length > 0 && (
                    <div className="flex flex-wrap items-center gap-2">
                      {c.citations.map((cit, idx) => (
                        <HoverCard
                          key={`${cit.doc_id}-${cit.clause_id}-${idx}`}
                          trigger={
                            <button
                              type="button"
                              onClick={() => openSourceViewer(cit)}
                              className="btn-3d-secondary inline-flex items-center gap-1.5 rounded-[8px] border border-[var(--border)] bg-[var(--surface-2)] px-2.5 py-1 font-mono text-[11px] text-[var(--text-2)] transition-all duration-150 hover:-translate-y-0.5 hover:border-[var(--accent)] hover:text-[var(--accent)] hover:shadow-[0_6px_14px_rgba(94,234,212,0.16)] cursor-pointer"
                            >
                              <FileText className="h-3 w-3" />
                              {cit.doc_id || 'doc'} · p.{cit.page} · Cl. {cit.clause_id}
                            </button>
                          }
                        >
                          <div className="space-y-1.5">
                            <div className="font-mono text-[11px] font-semibold text-[var(--accent)]">
                              {cit.doc_id} · Clause {cit.clause_id} (Page {cit.page})
                            </div>
                            <p className="text-[12px] leading-relaxed text-[var(--text-2)]">
                              {cit.span_text || 'Click to view highlighted clause in source document.'}
                            </p>
                          </div>
                        </HoverCard>
                      ))}
                    </div>
                  )}

                  {/* 4. Applicable Exceptions (collapsible) */}
                  {c.applicable_exceptions.length > 0 && (
                    <div className="rounded-[10px] border border-[var(--border)] bg-[var(--surface-2)] px-3 py-2">
                      <button
                        type="button"
                        onClick={() =>
                          setExpandedExceptions((prev) => ({ ...prev, [turn.id]: !excOpen }))
                        }
                        className="flex w-full items-center justify-between text-[12px] font-medium text-[var(--text-2)] cursor-pointer"
                      >
                        <span className="inline-flex items-center gap-1.5">
                          <ShieldAlert className="h-3.5 w-3.5 text-[var(--warning)]" />
                          Exceptions Considered ({c.applicable_exceptions.length})
                        </span>
                        {excOpen ? (
                          <ChevronDown className="h-3.5 w-3.5" />
                        ) : (
                          <ChevronRight className="h-3.5 w-3.5" />
                        )}
                      </button>
                      {excOpen && (
                        <ul className="mt-2 space-y-1 font-mono text-[11px] text-[var(--text-2)]">
                          {c.applicable_exceptions.map((ex, idx) => (
                            <li key={idx}>• {ex}</li>
                          ))}
                        </ul>
                      )}
                    </div>
                  )}

                  {/* 5. Assumptions in amber */}
                  {c.assumptions_made.length > 0 && (
                    <div className="flex flex-wrap items-center justify-between gap-2 rounded-[10px] border border-[var(--warning)]/30 bg-[var(--warning-soft)] px-3 py-2 text-[12px] text-[var(--warning)]">
                      <span>Assumptions: {c.assumptions_made.join('; ')}</span>
                      <button
                        type="button"
                        onClick={() => {
                          setInspectorOpen(true)
                          setInspectorTab('facts')
                        }}
                        className="underline cursor-pointer"
                      >
                        Provide this fact
                      </button>
                    </div>
                  )}

                  {/* Isolated Optional LLM Output */}
                  {c.llm_rephrased && (
                    <div className="rounded-[12px] border border-[var(--warning)]/35 bg-[var(--surface-2)] p-3 text-[12px]">
                      <Badge tone="warning">{c.llm_label}</Badge>
                      <p className="mt-2 text-[var(--text-1)]">{c.llm_rephrased}</p>
                    </div>
                  )}

                  {/* 6. Action Row */}
                  <div className="flex flex-wrap items-center gap-2 border-t border-[var(--border)] pt-3">
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => {
                        setActiveTurnId(turn.id)
                        setInspectorOpen(true)
                        setInspectorTab('proof')
                      }}
                    >
                      Show proof tree
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => void submitQuestion(`Why not: ${turn.question}`)}
                    >
                      Why not?
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => onNavigate('whatif')}>
                      What would change this?
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => {
                        setTeachQuestion(turn.question)
                        const topPred =
                          (c.understood_summary?.compiled_query as string | undefined)
                            ?.match(/\?-\s*([a-z0-9_]+)\(/i)?.[1] || 'custom_eligible'
                        setTeachDsl(
                          `rule R_CUSTOM_${Date.now().toString().slice(-4)} priority=9 source="manual":\n  IF attendance(S, A) AND A >= 70\n  THEN ${topPred}(S, yes)`,
                        )
                        setTeachDiff(null)
                        setTeachError(null)
                        setTeachOpen(true)
                      }}
                    >
                      <Sparkles className="h-3.5 w-3.5" /> Teach Clausio
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => {
                        void navigator.clipboard.writeText(c.one_line_answer)
                        pushToast({ title: 'Answer copied to clipboard', variant: 'success' })
                      }}
                    >
                      <Copy className="h-3.5 w-3.5" /> Copy
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => {
                        const md = [
                          `# Verified Reasoning Proof`,
                          `**Question:** ${turn.question}`,
                          `**Verdict:** ${c.verdict} (${(c.confidence.score * 100).toFixed(0)}% confidence)`,
                          `**Answer:** ${c.one_line_answer}`,
                          '',
                          '## Reasoning Steps',
                          ...c.step_by_step_reasoning.map((s, idx) => `${idx + 1}. ${s}`),
                          '',
                          '## Citations',
                          ...c.citations.map((cit) => `- ${cit.doc_id} · Cl. ${cit.clause_id} (p.${cit.page}): ${cit.span_text}`),
                        ].join('\n')
                        const blob = new Blob([md], { type: 'text/markdown' })
                        const url = URL.createObjectURL(blob)
                        const a = document.createElement('a')
                        a.href = url
                        a.download = `clausio_proof_${turn.id}.md`
                        a.click()
                        URL.revokeObjectURL(url)
                      }}
                    >
                      <Download className="h-3.5 w-3.5" /> Export MD
                    </Button>
                    {turn.response.turn_id && (
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={async () => {
                          const tid = turn.response.turn_id!
                          const res = await api.toggleHistoryBookmark(tid)
                          setStarredIds((prev) => ({ ...prev, [tid]: res.bookmarked }))
                          void refreshWorkspace(true)
                        }}
                      >
                        <Star
                          className={`h-3.5 w-3.5 ${
                            starredIds[turn.response.turn_id] ? 'fill-[var(--warning)] text-[var(--warning)]' : ''
                          }`}
                        />
                        {starredIds[turn.response.turn_id] ? 'Saved' : 'Save'}
                      </Button>
                    )}
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => {
                        const blob = new Blob([JSON.stringify(c, null, 2)], { type: 'application/json' })
                        const url = URL.createObjectURL(blob)
                        const a = document.createElement('a')
                        a.href = url
                        a.download = `clausio_answer_${turn.id}.json`
                        a.click()
                        URL.revokeObjectURL(url)
                      }}
                    >
                      <Download className="h-3.5 w-3.5" /> Export JSON
                    </Button>
                  </div>
                </div>
              </motion.div>
            )
          })}

          {teachOpen && (
            <div className="surface-card p-4 space-y-3 border-[var(--accent)]/40">
              <div className="flex items-center justify-between gap-2">
                <div>
                  <h3 className="text-[14px] font-semibold text-[var(--text-1)]">
                    Teach Clausio · Author Rule &amp; Re-Ask Diff
                  </h3>
                  <p className="text-[12px] text-[var(--text-3)]">
                    Write a deterministic Rule DSL statement, apply it to the KB, and compare before vs after.
                  </p>
                </div>
                <Button size="sm" variant="ghost" onClick={() => setTeachOpen(false)}>
                  <X className="h-3.5 w-3.5" /> Close
                </Button>
              </div>
              <Input
                aria-label="Question to re-evaluate"
                value={teachQuestion}
                onChange={(e) => setTeachQuestion(e.target.value)}
                placeholder="Question to re-evaluate..."
              />
              <Textarea
                aria-label="Teach rule DSL"
                rows={4}
                className="font-mono text-[12px]"
                value={teachDsl}
                onChange={(e) => setTeachDsl(e.target.value)}
              />
              {teachError && <div className="text-[12px] text-[var(--danger)]">{teachError}</div>}
              <div className="flex items-center gap-2">
                <Button
                  size="sm"
                  variant="primary"
                  loading={teachLoading}
                  onClick={async () => {
                    setTeachLoading(true)
                    setTeachError(null)
                    try {
                      const res = await api.teachRule({
                        dsl_text: teachDsl,
                        question: teachQuestion || activeTurn?.question || input,
                        session_id: sessionId,
                      })
                      setTeachDiff(res)
                      void refreshWorkspace(true)
                    } catch (e) {
                      setTeachError(e instanceof Error ? e.message : 'Unable to teach rule')
                    } finally {
                      setTeachLoading(false)
                    }
                  }}
                >
                  Apply Rule &amp; Re-Ask
                </Button>
              </div>
              {teachDiff && (
                <div className="grid gap-3 md:grid-cols-2 rounded-[12px] border border-[var(--border)] bg-[var(--surface-2)] p-3 text-[12px]">
                  <div className="space-y-1">
                    <div className="flex items-center gap-2">
                      <Badge tone="neutral">Before</Badge>
                      <Badge tone={verdictMeta(teachDiff.before_card.verdict).tone}>
                        {verdictMeta(teachDiff.before_card.verdict).label}
                      </Badge>
                    </div>
                    <p className="text-[var(--text-2)]">{teachDiff.before_card.one_line_answer}</p>
                  </div>
                  <div className="space-y-1">
                    <div className="flex items-center gap-2">
                      <Badge tone={teachDiff.changed ? 'success' : 'accent'}>
                        After {teachDiff.changed ? '· Changed' : '· Unchanged'}
                      </Badge>
                      <Badge tone={verdictMeta(teachDiff.after_card.verdict).tone}>
                        {verdictMeta(teachDiff.after_card.verdict).label}
                      </Badge>
                    </div>
                    <p className="font-medium text-[var(--text-1)]">{teachDiff.after_card.one_line_answer}</p>
                  </div>
                </div>
              )}
            </div>
          )}

          {loading && (
            <div className="surface-card space-y-3 p-5">
              <Skeleton className="h-5 w-48" />
              <Skeleton className="h-4 w-full" />
              <Skeleton className="h-16 w-full" />
            </div>
          )}
        </div>

        {/* Composer */}
        <div className="surface-card sticky bottom-4 p-3.5 space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <SegmentedControl<AskModeChip>
              value={mode}
              onChange={setMode}
              ariaLabel="Question mode selector"
              options={[
                { value: 'auto', label: 'Auto' },
                { value: 'lookup', label: 'Lookup' },
                { value: 'what_if', label: 'What-if' },
                { value: 'why', label: 'Why' },
                { value: 'why_not', label: 'Why-not' },
                { value: 'requirement', label: 'Requirement' },
              ]}
            />

            <Popover
              trigger={
                <Button size="sm" variant="secondary">
                  <Paperclip className="h-3.5 w-3.5" /> My situation ({attachedFacts.length})
                </Button>
              }
            >
              <div className="space-y-2.5 text-[12px]">
                <div className="font-semibold text-[var(--text-1)]">Attach Session Fact</div>
                <select
                  aria-label="Choose fact predicate"
                  value={newFactPred}
                  onChange={(e) => setNewFactPred(e.target.value)}
                  className="h-8 w-full rounded-[8px] border border-[var(--border)] bg-[var(--surface-1)] px-2 text-[var(--text-1)]"
                >
                  {(askableConcepts.length > 0
                    ? askableConcepts
                    : [{ id: 'attendance', label: 'Attendance (%)', predicate: 'attendance' }]
                  ).map((c) => (
                    <option key={c.id} value={c.predicate || c.id}>
                      {c.label}
                    </option>
                  ))}
                </select>
                <div className="flex gap-2">
                  <Input
                    value={newFactVal}
                    onChange={(e) => setNewFactVal(e.target.value)}
                    placeholder="Value (e.g. 72%)"
                  />
                  <Button
                    size="sm"
                    variant="primary"
                    onClick={() => {
                      if (!newFactVal.trim()) return
                      setAttachedFacts((prev) => [...prev, { predicate: newFactPred, value: newFactVal }])
                    }}
                  >
                    Add
                  </Button>
                </div>
                {attachedFacts.length > 0 && (
                  <div className="flex flex-wrap gap-1 pt-1">
                    {attachedFacts.map((af, idx) => (
                      <button
                        key={idx}
                        type="button"
                        onClick={() => setAttachedFacts((prev) => prev.filter((_, i) => i !== idx))}
                        className="inline-flex items-center gap-1 rounded-[8px] border border-[var(--accent)]/30 bg-[var(--accent-soft)] px-2 py-0.5 font-mono text-[11px] text-[var(--accent)] cursor-pointer"
                        title="Remove attached fact"
                      >
                        {af.predicate}={af.value} <X className="h-3 w-3" />
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </Popover>
          </div>

          <div className="flex items-end gap-2">
            <Textarea
              data-clausio-ask-input
              rows={2}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault()
                  void submitQuestion(input)
                }
              }}
              placeholder="Ask a question about policy rules, exceptions, or requirements... (Enter to ask, Shift+Enter for newline)"
            />
            <Button
              variant="primary"
              size="lg"
              loading={loading}
              onClick={() => void submitQuestion(input)}
              aria-label="Send question"
            >
              <Send className="h-4 w-4" />
            </Button>
          </div>
        </div>
      </div>

      {/* Right Inspector (380px collapsible) */}
      {inspectorOpen && (
        <aside className="w-full shrink-0 lg:w-[380px]">
          <div className="surface-card sticky top-20 p-4">
            <Tabs value={inspectorTab} onValueChange={setInspectorTab}>
              <TabsList className="w-full justify-between">
                <TabsTrigger value="understood" className="flex-1 justify-center">
                  Understood
                </TabsTrigger>
                <TabsTrigger value="proof" className="flex-1 justify-center">
                  Proof
                </TabsTrigger>
                <TabsTrigger value="facts" className="flex-1 justify-center">
                  Facts ({sessionFacts.length})
                </TabsTrigger>
              </TabsList>

              <TabsContent value="understood" className="mt-4 space-y-3 text-[12px]">
                {activeCard ? (
                  <>
                    <div>
                      <div className="text-[11px] text-[var(--text-3)]">Compiled Logical Query</div>
                      <div className="mt-1">
                        <CodeBlock
                          code={activeTurn?.response.query_text || String(activeCard.understood_summary?.compiled_query || 'N/A')}
                          language="querylang"
                        />
                      </div>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      <Badge tone="accent" mono>
                        intent: {String(activeCard.understood_summary?.intent || 'lookup')}
                      </Badge>
                      <Badge tone="info" mono>
                        confidence: {(activeCard.confidence.score * 100).toFixed(0)}%
                      </Badge>
                    </div>
                    {Array.isArray(activeCard.understood_summary?.matched_concepts) && (
                      <div className="space-y-1">
                        <div className="text-[11px] text-[var(--text-3)]">Matched Concepts</div>
                        {(activeCard.understood_summary.matched_concepts as { surface: string; score: number; match_type: string }[]).map(
                          (mc, idx) => (
                            <div
                              key={idx}
                              className="flex items-center justify-between rounded-[8px] border border-[var(--border)] bg-[var(--surface-2)] px-2.5 py-1.5"
                            >
                              <span className="font-mono text-[var(--text-1)]">{mc.surface}</span>
                              <span className="font-mono text-[11px] text-[var(--accent)]">
                                {mc.match_type} ({Math.round(mc.score * 100)}%)
                              </span>
                            </div>
                          ),
                        )}
                      </div>
                    )}
                  </>
                ) : (
                  <p className="text-[var(--text-3)]">
                    Submit a question to inspect how Clausio compiled concepts and rules.
                  </p>
                )}
              </TabsContent>

              <TabsContent value="proof" className="mt-4 max-h-[60vh] overflow-y-auto">
                <ProofTreeView proofs={activeCard?.proof_trees || []} sessionId={sessionId} />
              </TabsContent>

              <TabsContent value="facts" className="mt-4 space-y-2 text-[12px]">
                {sessionFacts.length === 0 ? (
                  <p className="text-[var(--text-3)]">No facts asserted in this dialogue session yet.</p>
                ) : (
                  <div className="space-y-1.5">
                    {sessionFacts.map((f) => (
                      <div
                        key={f.id}
                        className="flex items-center justify-between gap-2 rounded-[8px] border border-[var(--border)] bg-[var(--surface-2)] px-2.5 py-1.5 font-mono"
                      >
                        <span className="truncate text-[var(--text-1)]">
                          {f.predicate}({f.args.map((a) => a.value ?? a.name).join(', ')}) = {f.truth}
                        </span>
                        <button
                          type="button"
                          aria-label={`Retract ${f.predicate}`}
                          title="Retract fact from session"
                          onClick={async () => {
                            try {
                              const res = await api.retractFact(sessionId, f.predicate)
                              setSessionFacts(res.session_facts || [])
                              pushToast({ title: `Retracted ${f.predicate}`, variant: 'info' })
                            } catch (err) {
                              pushToast({
                                title: 'Retract failed',
                                description: err instanceof Error ? err.message : 'Error',
                                variant: 'danger',
                              })
                            }
                          }}
                          className="shrink-0 rounded p-0.5 text-[var(--text-3)] hover:bg-[var(--surface-3)] hover:text-[var(--danger)] cursor-pointer"
                        >
                          <X className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </TabsContent>
            </Tabs>
          </div>
        </aside>
      )}
    </div>
  )
}
