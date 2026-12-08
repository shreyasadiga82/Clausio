import { Check, Edit3, Play, Save, X } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { api } from '../api/client'
import { ProofTreeView } from '../components/ProofTreeView'
import { CodeEditor } from '../components/ui/CodeEditor'
import { DiffView } from '../components/ui/DataDisplay'
import { ErrorState, Skeleton } from '../components/ui/Overlays'
import {
  Badge,
  Button,
  Card,
  Input,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
  Textarea,
} from '../components/ui/Primitives'
import { useClausio } from '../context/ClausioContext'
import type { ExtractedItem, ProofNode, Rule } from '../types/clausio'

export function RuleStudioPage({ initialRuleId }: { initialRuleId?: string | null }) {
  const { kb, openSourceViewer, pushToast, refreshWorkspace } = useClausio()
  const [dslText, setDslText] = useState('')
  const [rules, setRules] = useState<Rule[]>([])
  const [selectedRuleId, setSelectedRuleId] = useState<string | null>(initialRuleId || null)
  const [saving, setSaving] = useState(false)
  const [dslError, setDslError] = useState<string | null>(null)
  const [diff, setDiff] = useState<{ added?: string[]; removed?: string[]; modified?: { id: string }[] } | null>(null)

  // Rule Tester state (initialized strictly from live loaded rules)
  const [testGoal, setTestGoal] = useState('')
  const [testFacts, setTestFacts] = useState('')
  const [testOut, setTestOut] = useState<{
    valid_syntax: boolean
    error?: string
    answer?: string
    solutions: Record<string, string>[]
    proofs?: ProofNode[]
  } | null>(null)

  // Review Queue state
  const [reviewItems, setReviewItems] = useState<ExtractedItem[]>([])
  const [reviewIdx, setReviewIdx] = useState(0)
  const [editDsl, setEditDsl] = useState('')
  const [editingReview, setEditingReview] = useState(false)

  const loadStudio = useCallback(async () => {
    try {
      const [rData, qData] = await Promise.all([api.getRules(), api.getReviewQueue()])
      setRules(rData.rules)
      setDslText(rData.dsl_text)
      setReviewItems(qData)
      if (rData.rules.length > 0) {
        setTestGoal((prev) => prev || `?- ${rData.rules[0].head.predicate}(applicable, Out).`)
      }
    } catch (e) {
      setDslError(e instanceof Error ? e.message : 'Failed to load rules')
    }
  }, [])

  useEffect(() => {
    void loadStudio()
  }, [loadStudio])

  useEffect(() => {
    if (!initialRuleId) return
    setSelectedRuleId(initialRuleId)
    const found = rules.find((r) => r.id === initialRuleId)
    if (found) {
      setTestGoal(`?- ${found.head.predicate}(me, Out).`)
    }
  }, [initialRuleId, rules])

  const predicates = Array.from(
    new Set((kb?.concepts || []).map((c) => c.predicate || c.id)),
  )

  const handleSaveRules = async () => {
    setSaving(true)
    setDslError(null)
    try {
      const res = await api.updateRules(dslText, true)
      setDiff(res.diff as { added?: string[]; removed?: string[]; modified?: { id: string }[] })
      await refreshWorkspace()
      pushToast({ title: `Saved ${res.rules_count} rules (KB v${res.version})`, variant: 'success' })
    } catch (e) {
      setDslError(e instanceof Error ? e.message : 'Syntax or validation error')
    } finally {
      setSaving(false)
    }
  }

  const handleTestRules = async () => {
    setDslError(null)
    try {
      const factsList = testFacts
        .split('\n')
        .map((s) => s.trim())
        .filter(Boolean)
      const res = await api.testRule(dslText, testGoal, factsList)
      setTestOut(res)
      if (!res.valid_syntax && res.error) setDslError(res.error)
    } catch (e) {
      setDslError(e instanceof Error ? e.message : 'Rule test error')
    }
  }

  const currentReview = reviewItems[reviewIdx] || null

  useEffect(() => {
    if (!currentReview) return
    setEditDsl(
      currentReview.suggested_dsl ||
        JSON.stringify(currentReview.rule || currentReview.fact || {}, null, 2),
    )
    setEditingReview(false)
  }, [currentReview])

  const handleReviewAction = useCallback(
    async (action: 'accept' | 'reject' | 'edit') => {
      if (!currentReview) return
      try {
        await api.reviewItem(
          currentReview.id,
          action,
          action === 'edit' ? editDsl : undefined,
        )
        setEditingReview(false)
        setReviewItems((prev) =>
          prev.map((it) =>
            it.id === currentReview.id
              ? { ...it, status: action === 'accept' ? 'accepted' : action === 'reject' ? 'rejected' : 'edited' }
              : it,
          ),
        )
        await refreshWorkspace()
        pushToast({ title: `Review item ${action}ed`, variant: 'success' })
      } catch (e) {
        pushToast({
          title: 'Review action failed',
          description: e instanceof Error ? e.message : 'Unknown error',
          variant: 'danger',
        })
      }
    },
    [currentReview, editDsl, pushToast, refreshWorkspace],
  )

  // Keyboard shortcuts for Review Queue: A, E, R, J, K
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null
      if (target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.closest('.cm-editor'))) {
        return
      }
      const k = e.key.toLowerCase()
      if (k === 'j') setReviewIdx((i) => Math.min(Math.max(0, reviewItems.length - 1), i + 1))
      if (k === 'k') setReviewIdx((i) => Math.max(0, i - 1))
      if (k === 'a') void handleReviewAction('accept')
      if (k === 'r') void handleReviewAction('reject')
      if (k === 'e') setEditingReview(true)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [reviewItems.length, handleReviewAction])

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold tracking-[-0.02em] text-[var(--text-1)]">
            Rule Studio
          </h1>
          <p className="text-[12px] text-[var(--text-3)]">
            Edit Clausio Rule DSL with syntax highlighting, live validation, dry-run testing, review queue, and KB diff.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="secondary" onClick={handleTestRules}>
            <Play className="h-3.5 w-3.5" /> Test DSL
          </Button>
          <Button variant="primary" loading={saving} onClick={handleSaveRules}>
            <Save className="h-3.5 w-3.5" /> Validate &amp; Apply
          </Button>
        </div>
      </div>

      {dslError && <ErrorState title="Rule DSL / Validation Error" message={dslError} />}

      <Tabs defaultValue="editor">
        <TabsList>
          <TabsTrigger value="editor">Editor &amp; Tester ({rules.length} rules)</TabsTrigger>
          <TabsTrigger value="review">Review Queue ({reviewItems.length})</TabsTrigger>
          <TabsTrigger value="diff">KB Version Diff</TabsTrigger>
        </TabsList>

        <TabsContent value="editor" className="mt-4">
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
            {/* Pane 1: Rule List */}
            <Card className="h-[520px] overflow-y-auto p-3 lg:col-span-3">
              <div className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-[var(--text-3)]">
                Rules
              </div>
              <div className="space-y-1">
                {rules.map((r) => (
                  <button
                    key={r.id}
                    type="button"
                    onClick={() => {
                      setSelectedRuleId(r.id)
                      setTestGoal(`?- ${r.head.predicate}(me, Out).`)
                    }}
                    className={`w-full rounded-[8px] px-2.5 py-2 text-left transition-colors cursor-pointer ${
                      selectedRuleId === r.id
                        ? 'bg-[var(--accent-soft)] text-[var(--accent)]'
                        : 'hover:bg-[var(--surface-2)] text-[var(--text-1)]'
                    }`}
                  >
                    <div className="truncate font-mono text-[12px] font-medium">{r.id}</div>
                    <div className="truncate text-[11px] text-[var(--text-3)]">
                      {r.head.predicate} · p{r.priority} · Cl. {r.source?.clause_id || '?'}
                    </div>
                  </button>
                ))}
              </div>
            </Card>

            {/* Pane 2: CodeMirror 6 DSL Editor */}
            <div className="lg:col-span-5">
              {dslText ? (
                <CodeEditor
                  value={dslText}
                  onChange={setDslText}
                  predicates={predicates}
                  height="520px"
                />
              ) : (
                <Skeleton className="h-[520px]" />
              )}
            </div>

            {/* Pane 3: Test This Rule */}
            <Card className="flex h-[520px] flex-col gap-3 overflow-y-auto p-4 lg:col-span-4">
              <div className="text-[13px] font-semibold text-[var(--text-1)]">Test Rule Snippet</div>
              <div>
                <label className="text-[11px] text-[var(--text-3)]">Goal Query</label>
                <Input
                  value={testGoal}
                  onChange={(e) => setTestGoal(e.target.value)}
                  className="mt-1 font-mono"
                />
              </div>
              <div>
                <label className="text-[11px] text-[var(--text-3)]">Test Facts (one per line)</label>
                <Textarea
                  rows={4}
                  value={testFacts}
                  onChange={(e) => setTestFacts(e.target.value)}
                  className="mt-1 font-mono"
                />
              </div>
              <Button variant="primary" size="sm" onClick={handleTestRules}>
                <Play className="h-3.5 w-3.5" /> Run Test Query
              </Button>

              {testOut && (
                <div className="space-y-2 border-t border-[var(--border)] pt-3">
                  <div className="flex items-center gap-2">
                    <Badge tone={testOut.answer === 'true' ? 'success' : 'warning'} mono>
                      answer: {testOut.answer || 'error'}
                    </Badge>
                  </div>
                  {testOut.solutions?.length > 0 && (
                    <pre className="rounded-[8px] bg-[var(--surface-2)] p-2 font-mono text-[11px] text-[var(--accent)]">
                      {JSON.stringify(testOut.solutions)}
                    </pre>
                  )}
                  {testOut.proofs && <ProofTreeView proofs={testOut.proofs} />}
                </div>
              )}
            </Card>
          </div>
        </TabsContent>

        <TabsContent value="review" className="mt-4">
          {currentReview ? (
            <Card className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Badge tone="accent" mono>
                    Item {reviewIdx + 1} / {reviewItems.length}
                  </Badge>
                  <Badge tone="neutral" mono>
                    status: {currentReview.status}
                  </Badge>
                  <Badge tone="info" mono>
                    pattern: {currentReview.pattern_id}
                  </Badge>
                  {currentReview.pattern_id === 'universal_draft' && (
                    <Badge tone="warning" mono>
                      Draft Suggestion
                    </Badge>
                  )}
                </div>
                <div className="flex items-center gap-2 font-mono text-[11px] text-[var(--text-3)]">
                  <span>Shortcuts: A Accept · E Edit · R Reject · J/K Next/Prev</span>
                </div>
              </div>

              <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface-2)] p-4">
                  <div className="mb-2 flex items-center justify-between">
                    <span className="font-mono text-[12px] text-[var(--accent)]">
                      Clause {currentReview.clause_id}
                    </span>
                    <button
                      type="button"
                      onClick={() => {
                        const src = currentReview.rule?.source || currentReview.fact?.source
                        if (src) openSourceViewer(src)
                      }}
                      className="text-[12px] text-[var(--text-2)] hover:text-[var(--accent)] cursor-pointer"
                    >
                      Open in Document →
                    </button>
                  </div>
                  <p className="text-[13px] leading-relaxed text-[var(--text-1)]">
                    {(currentReview.rule?.source || currentReview.fact?.source)?.span_text || 'Source span captured from extraction report.'}
                  </p>
                </div>

                <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface-2)] p-4">
                  <div className="mb-2 text-[12px] font-medium text-[var(--text-2)]">
                    {currentReview.pattern_id === 'universal_draft'
                      ? 'Suggested Draft Rule (unmatched normative clause)'
                      : `Extracted ${currentReview.item_type.toUpperCase()} (confidence ${(currentReview.confidence * 100).toFixed(0)}%)`}
                  </div>
                  {editingReview ? (
                    <Textarea
                      rows={5}
                      value={editDsl}
                      onChange={(e) => setEditDsl(e.target.value)}
                      className="font-mono"
                    />
                  ) : (
                    <pre className="overflow-auto whitespace-pre-wrap font-mono text-[12px] text-[var(--text-1)]">
                      {currentReview.suggested_dsl || JSON.stringify(currentReview.rule || currentReview.fact, null, 2)}
                    </pre>
                  )}
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex gap-2">
                  <Button size="sm" variant="secondary" onClick={() => setReviewIdx((i) => Math.max(0, i - 1))}>
                    Prev (K)
                  </Button>
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => setReviewIdx((i) => Math.min(reviewItems.length - 1, i + 1))}
                  >
                    Next (J)
                  </Button>
                </div>
                <div className="flex gap-2">
                  <Button size="sm" variant="primary" onClick={() => void handleReviewAction('accept')}>
                    <Check className="h-3.5 w-3.5" /> Accept (A)
                  </Button>
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => {
                      if (editingReview) {
                        void handleReviewAction('edit')
                      } else {
                        setEditingReview(true)
                      }
                    }}
                  >
                    <Edit3 className="h-3.5 w-3.5" /> {editingReview ? 'Save Edit' : 'Edit (E)'}
                  </Button>
                  <Button size="sm" variant="danger" onClick={() => void handleReviewAction('reject')}>
                    <X className="h-3.5 w-3.5" /> Reject (R)
                  </Button>
                </div>
              </div>
            </Card>
          ) : (
            <Card>
              <p className="text-[13px] text-[var(--text-3)]">No pending review items in queue.</p>
            </Card>
          )}
        </TabsContent>

        <TabsContent value="diff" className="mt-4">
          <Card className="space-y-3">
            <h2 className="text-[14px] font-semibold text-[var(--text-1)]">
              Latest KB Version Diff (v{kb?.version ?? 0})
            </h2>
            <DiffView
              added={diff?.added || []}
              removed={diff?.removed || []}
              modified={diff?.modified || []}
            />
          </Card>
        </TabsContent>
      </Tabs>
    </div>
  )
}
