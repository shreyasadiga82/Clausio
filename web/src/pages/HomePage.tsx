import { motion, useReducedMotion } from 'framer-motion'
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  BarChart3,
  BookOpen,
  CheckCircle2,
  Code2,
  Database,
  FileText,
  FlaskConical,
  GitBranch,
  History,
  MessageSquare,
  ShieldAlert,
  Sparkles,
  UploadCloud,
  UserCheck,
} from 'lucide-react'
import { useMemo, useState } from 'react'
import {
  Bar,
  BarChart,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip as ReTooltip,
  XAxis,
  YAxis,
} from 'recharts'
import type { RouteKey } from '../components/CommandPalette'
import { api } from '../api/client'
import { CytoscapeKBGraph } from '../components/CytoscapeKBGraph'
import { HeroScene3D, StaggerGroup, StaggerItem } from '../components/ui/Motion3D'
import { EmptyState, ErrorState, Skeleton } from '../components/ui/Overlays'
import { Badge, Button, Card, MetricCard } from '../components/ui/Primitives'
import { useClausio } from '../context/ClausioContext'

function formatRelative(ts: number): string {
  const diff = Math.max(0, Math.round(Date.now() / 1000 - ts))
  if (diff < 60) return `${diff}s ago`
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`
  return `${Math.floor(diff / 3600)}h ago`
}

export function HomePage({
  onNavigate,
  onAskQuestion,
}: {
  onNavigate: (r: RouteKey) => void
  onAskQuestion: (q: string) => void
}) {
  const {
    isAdmin,
    demoMode,
    documents,
    kb,
    askableSummary,
    history,
    evalResults,
    extractionReports,
    activity,
    loadingWorkspace,
    workspaceError,
    refreshWorkspace,
    openSourceViewer,
  } = useClausio()

  const [heroInput, setHeroInput] = useState('')
  const reduced = useReducedMotion()

  const coveragePct = useMemo(() => {
    const reps = Object.values(extractionReports)
    if (reps.length === 0) return 0
    const sum = reps.reduce((acc, r) => acc + (r.coverage?.clause_coverage_pct || 0), 0)
    return sum / reps.length
  }, [extractionReports])

  const unmatchedTop = useMemo(() => {
    const all: { docId: string; clauseId: string; page: number; text: string; score: number }[] = []
    for (const [docId, rep] of Object.entries(extractionReports)) {
      for (const u of rep.coverage?.unmatched_ranked || []) {
        all.push({
          docId,
          clauseId: u.clause_id,
          page: u.page,
          text: u.text,
          score: u.importance_score,
        })
      }
    }
    return all.sort((a, b) => b.score - a.score).slice(0, 3)
  }, [extractionReports])

  // Suggested questions synthesized dynamically from real live predicates (zero demo fixtures)
  const suggestedChips = useMemo(() => {
    const preds = Array.from(
      new Set(
        kb?.rules.map((r) => r.head.predicate) ?? askableSummary?.active_goal_predicates ?? [],
      ),
    )
    if (preds.length === 0) return []
    const concepts = kb?.concepts ?? askableSummary?.askable_concepts ?? []
    return preds.slice(0, 3).map((pred) => {
      const label =
        concepts.find((c) => (c.predicate || c.id) === pred)?.label || pred.replace(/_/g, ' ')
      return `What are the rules for ${label.toLowerCase()}?`
    })
  }, [kb, askableSummary])

  const submitHero = () => {
    const q = heroInput.trim()
    if (!q) return
    onAskQuestion(q)
  }

  if (workspaceError) {
    return (
      <ErrorState
        title="Backend connection issue"
        message={workspaceError}
        onRetry={() => void refreshWorkspace()}
      />
    )
  }

  if (!loadingWorkspace && documents.length === 0) {
    return (
      <EmptyState
        icon={<UploadCloud className="h-5 w-5" />}
        title={isAdmin ? 'Workspace has no documents yet' : 'Waiting for workspace documents'}
        description={
          isAdmin
            ? 'Upload rule-heavy DOCX, PDF, or TXT policy documents to build the synced Knowledge Base, or load the bundled sample corpus.'
            : 'An administrator has not published regulatory documents to this workspace yet. This portal will sync automatically as soon as documents are ingested.'
        }
        action={
          isAdmin ? (
            <div className="flex flex-wrap items-center justify-center gap-2.5">
              <Button variant="primary" onClick={() => onNavigate('upload')}>
                Upload Documents
              </Button>
              {demoMode && (
                <Button
                  variant="secondary"
                  onClick={async () => {
                    await api.loadSamples()
                    await refreshWorkspace()
                  }}
                >
                  Load Samples
                </Button>
              )}
            </div>
          ) : (
            <Button variant="secondary" onClick={() => void refreshWorkspace()}>
              Check Sync Status
            </Button>
          )
        }
      />
    )
  }

  const categoryChartData = (evalResults?.categories || []).map((c) => ({
    name: c.category.replace(/_/g, ' ').slice(0, 10),
    acc: Math.round(c.accuracy * 100),
  }))

  const historyData = (evalResults?.history || []).map((h) => ({
    run: `#${h.run}`,
    acc: Math.round(h.overall_accuracy * 100),
  }))

  return (
    <div className="space-y-5">
      {/* Row 1: Hero Card + 3 Stacked Live Metric Cards */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <motion.section
          initial={reduced ? false : { opacity: 0, y: 10, scale: 0.992 }}
          animate={{ opacity: 1, y: 0, scale: 1 }}
          transition={{ duration: 0.28, ease: [0.22, 1, 0.36, 1] }}
          style={{ background: 'var(--hero-gradient)' }}
          className="surface-card-3d relative overflow-hidden rounded-[24px] lg:col-span-8"
        >
          <div className="hero-grain pointer-events-none absolute inset-0" />
          <HeroScene3D />
          <div className="relative z-10 flex h-full flex-col justify-between p-6 md:p-8">
            <div className="max-w-xl">
              <div className="inline-flex items-center gap-2 rounded-full border border-[var(--border-strong)] bg-[var(--surface-2)]/85 px-3 py-1 text-[11px] font-medium text-[var(--text-2)]">
                <span>Document QA</span>
                <span className="text-[var(--accent)]">·</span>
                <span>Logical Reasoning</span>
              </div>
              <h1 className="mt-4 text-[44px] font-semibold leading-[1.02] tracking-[-0.03em] text-[var(--text-1)] md:text-[56px]">
                Clausio
              </h1>
              <p className="mt-2 text-[20px] font-medium tracking-[-0.02em] text-[var(--text-1)] md:text-[24px]">
                Ask. Reason. <span className="text-[var(--accent)]">Verify.</span>
              </p>
              <p className="mt-2.5 max-w-md text-[13px] leading-relaxed text-[var(--text-2)]">
                Deterministic Knowledge Representation and defeasible logical inference over policy clauses — zero RAG or LLM calls in the reasoning path.
              </p>
            </div>

            <div className="mt-7 space-y-3">
              <div className="flex items-center gap-2 rounded-[14px] border border-[var(--border-strong)] bg-[var(--surface-2)]/95 p-1.5 pl-3.5 shadow-sm focus-within:border-[var(--accent)]">
                <Sparkles className="h-4 w-4 shrink-0 text-[var(--accent)]" aria-hidden="true" />
                <input
                  data-clausio-ask-input
                  value={heroInput}
                  onChange={(e) => setHeroInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') submitHero()
                  }}
                  placeholder="Ask anything about your documents (press / to focus)..."
                  aria-label="Ask anything about your documents"
                  className="h-9 w-full bg-transparent text-[13px] text-[var(--text-1)] placeholder:text-[var(--text-3)] focus:outline-none"
                />
                <Button variant="primary" size="md" onClick={submitHero} aria-label="Submit question">
                  <ArrowRight className="h-4 w-4" />
                </Button>
              </div>

              {suggestedChips.length > 0 && (
                <div className="flex flex-wrap gap-2">
                  {suggestedChips.map((chip) => (
                    <button
                      key={chip}
                      type="button"
                      onClick={() => onAskQuestion(chip)}
                      className="inline-flex max-w-full items-center gap-1.5 rounded-[10px] border border-[var(--border)] bg-[var(--surface-2)]/85 px-3 py-1.5 text-left text-[12px] text-[var(--text-2)] transition-colors hover:border-[var(--border-strong)] hover:text-[var(--text-1)] cursor-pointer"
                    >
                      <span className="truncate max-w-[230px]">{chip}</span>
                      <ArrowRight className="h-3 w-3 shrink-0 text-[var(--accent)]" />
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>
        </motion.section>

        {/* Right Metric Column — strictly live backend metrics */}
        <StaggerGroup className="flex flex-col justify-between gap-4 lg:col-span-4">
          {loadingWorkspace ? (
            <>
              <Skeleton className="h-24" />
              <Skeleton className="h-24" />
              <Skeleton className="h-24" />
            </>
          ) : (
            <>
              <StaggerItem>
                <MetricCard
                  label="Documents Loaded"
                  value={documents.length}
                  sublabel={`${documents.reduce((a, d) => a + d.clauses_count, 0)} parsed clauses`}
                  icon={<FileText className="h-4 w-4" />}
                  dotTone="success"
                  onClick={() => onNavigate(isAdmin ? 'upload' : 'ask')}
                />
              </StaggerItem>
              {isAdmin ? (
                <>
                  <StaggerItem>
                    <MetricCard
                      label="Knowledge Facts & Rules"
                      value={kb?.facts.length ?? 0}
                      sublabel={`${kb?.rules.length ?? 0} defeasible/strict rules`}
                      icon={<Database className="h-4 w-4" />}
                      dotTone="info"
                      onClick={() => onNavigate('kb')}
                    />
                  </StaggerItem>
                  <StaggerItem>
                    <MetricCard
                      label="Extraction Coverage"
                      value={coveragePct}
                      decimals={1}
                      suffix="%"
                      sublabel="Mean clause extraction coverage"
                      icon={<CheckCircle2 className="h-4 w-4" />}
                      dotTone="accent"
                      onClick={() => onNavigate('rules')}
                    />
                  </StaggerItem>
                </>
              ) : (
                <>
                  <StaggerItem>
                    <MetricCard
                      label="Policy Topics Covered"
                      value={askableSummary?.askable_concepts.length ?? 0}
                      sublabel={`${askableSummary?.rules_count ?? 0} active rules synced`}
                      icon={<BookOpen className="h-4 w-4" />}
                      dotTone="info"
                      onClick={() => onNavigate('whatif')}
                    />
                  </StaggerItem>
                  <StaggerItem>
                    <MetricCard
                      label="My Saved Queries"
                      value={history.length}
                      sublabel={`${history.filter((h) => h.bookmarked).length} bookmarked proofs`}
                      icon={<History className="h-4 w-4" />}
                      dotTone="accent"
                      onClick={() => onNavigate('history')}
                    />
                  </StaggerItem>
                </>
              )}
            </>
          )}
        </StaggerGroup>
      </div>

      {!isAdmin ? (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <Card className="lg:col-span-4">
            <h2 className="text-[14px] font-semibold text-[var(--text-1)]">Quick Access</h2>
            <div className="mt-3 grid grid-cols-2 gap-2.5">
              {[
                { title: 'Ask a Question', sub: 'Proof tree & citations', icon: <MessageSquare className="h-4 w-4 text-[var(--accent)]" />, route: 'ask' as RouteKey },
                { title: 'What-If Simulator', sub: 'Simulate scenarios', icon: <FlaskConical className="h-4 w-4 text-[var(--warning)]" />, route: 'whatif' as RouteKey },
                { title: 'My History', sub: 'Saved proofs & stars', icon: <History className="h-4 w-4 text-[var(--info)]" />, route: 'history' as RouteKey },
                { title: 'Account', sub: 'OTP verify & security', icon: <UserCheck className="h-4 w-4 text-[var(--success)]" />, route: 'account' as RouteKey },
              ].map((q) => (
                <button
                  key={q.title}
                  type="button"
                  onClick={() => onNavigate(q.route)}
                  className="btn-3d-secondary flex flex-col justify-between rounded-[12px] border border-[var(--border)] bg-[var(--surface-2)] p-3 text-left transition-all duration-150 hover:-translate-y-0.5 hover:border-[var(--border-strong)] cursor-pointer"
                >
                  <div className="flex items-center justify-between">
                    {q.icon}
                    <ArrowRight className="h-3.5 w-3.5 text-[var(--text-3)]" />
                  </div>
                  <div className="mt-3">
                    <div className="text-[13px] font-medium text-[var(--text-1)]">{q.title}</div>
                    <div className="text-[11px] text-[var(--text-3)]">{q.sub}</div>
                  </div>
                </button>
              ))}
            </div>
          </Card>

          <Card className="lg:col-span-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <History className="h-4 w-4 text-[var(--accent)]" />
                <h2 className="text-[14px] font-semibold text-[var(--text-1)]">My Recent Queries</h2>
              </div>
              <button
                type="button"
                onClick={() => onNavigate('history')}
                className="text-[12px] text-[var(--accent)] hover:underline cursor-pointer"
              >
                View All →
              </button>
            </div>
            <ul className="mt-3 space-y-2">
              {history.slice(0, 5).map((h) => (
                <li key={h.id}>
                  <button
                    type="button"
                    onClick={() => onAskQuestion(h.question)}
                    className="flex w-full items-start justify-between gap-2 rounded-[10px] border border-transparent px-2 py-1.5 text-left hover:border-[var(--border)] hover:bg-[var(--surface-2)] cursor-pointer"
                  >
                    <span className="truncate text-[12px] text-[var(--text-1)]">{h.question}</span>
                    <Badge tone={h.verdict === 'yes' ? 'success' : h.verdict === 'no' ? 'danger' : 'neutral'}>
                      {h.verdict}
                    </Badge>
                  </button>
                </li>
              ))}
              {history.length === 0 && (
                <li className="text-[12px] text-[var(--text-3)]">Ask your first question to build history.</li>
              )}
            </ul>
          </Card>

          <Card className="lg:col-span-4">
            <div className="flex items-center gap-2">
              <Activity className="h-4 w-4 text-[var(--info)]" />
              <h2 className="text-[14px] font-semibold text-[var(--text-1)]">Live Document Updates</h2>
            </div>
            <ul className="mt-3 space-y-2">
              {activity.slice(0, 5).map((ev) => (
                <li
                  key={ev.id}
                  className="flex items-start justify-between gap-2 rounded-[10px] px-2 py-1.5"
                >
                  <span className="flex items-start gap-2 min-w-0">
                    <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-[var(--success)]" />
                    <span className="truncate text-[12px] text-[var(--text-2)]">{ev.summary}</span>
                  </span>
                  <span className="shrink-0 font-mono text-[11px] text-[var(--text-3)]">
                    {formatRelative(ev.timestamp)}
                  </span>
                </li>
              ))}
              {activity.length === 0 && (
                <li className="text-[12px] text-[var(--text-3)]">Workspace synchronized.</li>
              )}
            </ul>
          </Card>
        </div>
      ) : (
        <>

      {/* Row 2: Evaluation Overview | Quick Access | Recent Activity */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <Card className="lg:col-span-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <BarChart3 className="h-4 w-4 text-[var(--accent)]" />
              <h2 className="text-[14px] font-semibold text-[var(--text-1)]">Evaluation Overview</h2>
            </div>
            <Badge tone="accent" mono>
              {evalResults ? `${(evalResults.overall_accuracy * 100).toFixed(1)}%` : '—'}
            </Badge>
          </div>

          <div className="mt-3 h-40">
            {categoryChartData.length > 0 ? (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={categoryChartData} margin={{ top: 6, right: 4, left: -24, bottom: 0 }}>
                  <XAxis dataKey="name" tick={{ fill: 'var(--text-3)', fontSize: 10 }} interval={1} axisLine={false} tickLine={false} />
                  <YAxis domain={[0, 100]} tick={{ fill: 'var(--text-3)', fontSize: 10 }} axisLine={false} tickLine={false} />
                  <ReTooltip
                    contentStyle={{
                      backgroundColor: 'var(--surface-2)',
                      border: '1px solid var(--border-strong)',
                      borderRadius: '10px',
                      fontSize: '12px',
                    }}
                  />
                  <Bar dataKey="acc" fill="var(--accent)" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            ) : (
              <div className="flex h-full items-center justify-center text-[12px] text-[var(--text-3)]">
                Run evaluation to view category bars
              </div>
            )}
          </div>

          {historyData.length > 0 && (
            <div className="mt-2 flex items-center justify-between border-t border-[var(--border)] pt-2 text-[11px] text-[var(--text-3)]">
              <span>Last {historyData.length} eval runs</span>
              <div className="h-7 w-24">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={historyData}>
                    <Line type="monotone" dataKey="acc" stroke="var(--success)" strokeWidth={1.8} dot={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>
          )}
        </Card>

        <Card className="lg:col-span-4">
          <div className="flex items-center justify-between">
            <h2 className="text-[14px] font-semibold text-[var(--text-1)]">Quick Access</h2>
            <span className="font-mono text-[11px] text-[var(--text-3)]">G + Key</span>
          </div>
          <div className="mt-3 grid grid-cols-2 gap-2.5">
            {[
              {
                title: 'Ask a Question',
                sub: 'Proof tree & citations',
                icon: <MessageSquare className="h-4 w-4 text-[var(--accent)]" />,
                route: 'ask' as RouteKey,
              },
              {
                title: 'Explore KB',
                sub: 'Graph & ontology',
                icon: <BookOpen className="h-4 w-4 text-[var(--info)]" />,
                route: 'kb' as RouteKey,
              },
              {
                title: 'Run What-If',
                sub: 'Simulate & invert',
                icon: <FlaskConical className="h-4 w-4 text-[var(--warning)]" />,
                route: 'whatif' as RouteKey,
              },
              {
                title: 'Check Consistency',
                sub: 'Detect conflicts',
                icon: <ShieldAlert className="h-4 w-4 text-[var(--success)]" />,
                route: 'consistency' as RouteKey,
              },
            ].map((q) => (
              <button
                key={q.title}
                type="button"
                onClick={() => onNavigate(q.route)}
                className="btn-3d-secondary flex flex-col justify-between rounded-[12px] border border-[var(--border)] bg-[var(--surface-2)] p-3 text-left transition-all duration-150 hover:-translate-y-0.5 hover:border-[var(--border-strong)] cursor-pointer"
              >
                <div className="flex items-center justify-between">
                  {q.icon}
                  <ArrowRight className="h-3.5 w-3.5 text-[var(--text-3)]" />
                </div>
                <div className="mt-3">
                  <div className="text-[13px] font-medium text-[var(--text-1)]">{q.title}</div>
                  <div className="text-[11px] text-[var(--text-3)]">{q.sub}</div>
                </div>
              </button>
            ))}
          </div>
        </Card>

        <Card className="lg:col-span-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Activity className="h-4 w-4 text-[var(--info)]" />
              <h2 className="text-[14px] font-semibold text-[var(--text-1)]">Recent Activity</h2>
            </div>
            <button
              type="button"
              onClick={() => onNavigate('kb')}
              className="text-[12px] text-[var(--accent)] hover:underline cursor-pointer"
            >
              View KB →
            </button>
          </div>
          <ul className="mt-3 space-y-2">
            {activity.slice(0, 5).map((ev) => (
              <li key={ev.id}>
                <button
                  type="button"
                  onClick={() => {
                    const map: Record<string, RouteKey> = {
                      '/kb': 'kb',
                      '/rules': 'rules',
                      '/ask': 'ask',
                      '/eval': 'eval',
                      '/upload': 'upload',
                    }
                    onNavigate(map[ev.route] || 'home')
                  }}
                  className="flex w-full items-start justify-between gap-2 rounded-[10px] border border-transparent px-2 py-1.5 text-left transition-colors hover:border-[var(--border)] hover:bg-[var(--surface-2)] cursor-pointer"
                >
                  <span className="flex items-start gap-2 min-w-0">
                    <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-[var(--accent)]" />
                    <span className="truncate text-[12px] text-[var(--text-1)]">{ev.summary}</span>
                  </span>
                  <span className="shrink-0 font-mono text-[11px] text-[var(--text-3)]">
                    {formatRelative(ev.timestamp)}
                  </span>
                </button>
              </li>
            ))}
            {activity.length === 0 && (
              <li className="text-[12px] text-[var(--text-3)]">No activity recorded yet.</li>
            )}
          </ul>
        </Card>
      </div>

      {/* Row 3: Knowledge Graph preview | Featured Tools | Needs attention (replaces Upgrade banner) */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <Card className="lg:col-span-4">
          <div className="mb-2.5 flex items-center justify-between">
            <h2 className="text-[14px] font-semibold text-[var(--text-1)]">Knowledge Graph</h2>
            <Button size="sm" variant="secondary" onClick={() => onNavigate('kb')}>
              Open Graph →
            </Button>
          </div>
          {kb ? (
            <CytoscapeKBGraph kb={kb} compact height="185px" />
          ) : (
            <Skeleton className="h-[185px]" />
          )}
        </Card>

        <Card className="lg:col-span-4">
          <h2 className="text-[14px] font-semibold text-[var(--text-1)]">Reasoning Tools</h2>
          <div className="mt-3 grid grid-cols-2 gap-2.5">
            {[
              { title: 'Proof Explorer', sub: 'Inspect derivations', route: 'ask' as RouteKey, icon: <GitBranch className="h-4 w-4 text-[var(--accent)]" /> },
              { title: 'Requirement Solver', sub: 'Minimum bounds', route: 'whatif' as RouteKey, icon: <FlaskConical className="h-4 w-4 text-[var(--info)]" /> },
              { title: 'Rule Studio', sub: 'DSL & review queue', route: 'rules' as RouteKey, icon: <Code2 className="h-4 w-4 text-[var(--success)]" /> },
              { title: 'Eval Dashboard', sub: 'Category & ablation', route: 'eval' as RouteKey, icon: <BarChart3 className="h-4 w-4 text-[var(--warning)]" /> },
            ].map((t) => (
              <button
                key={t.title}
                type="button"
                onClick={() => onNavigate(t.route)}
                className="flex flex-col justify-between rounded-[12px] border border-[var(--border)] bg-[var(--surface-2)] p-3 text-left transition-all hover:-translate-y-px hover:border-[var(--border-strong)] cursor-pointer"
              >
                <div className="flex items-center justify-between">
                  {t.icon}
                  <ArrowRight className="h-3.5 w-3.5 text-[var(--text-3)]" />
                </div>
                <div className="mt-2.5">
                  <div className="text-[13px] font-medium text-[var(--text-1)]">{t.title}</div>
                  <div className="text-[11px] text-[var(--text-3)]">{t.sub}</div>
                </div>
              </button>
            ))}
          </div>
        </Card>

        <Card className="lg:col-span-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <AlertTriangle className="h-4 w-4 text-[var(--warning)]" />
              <h2 className="text-[14px] font-semibold text-[var(--text-1)]">Needs Attention</h2>
            </div>
            <button
              type="button"
              onClick={() => onNavigate('consistency')}
              className="text-[12px] text-[var(--accent)] hover:underline cursor-pointer"
            >
              Audit →
            </button>
          </div>
          <p className="mt-1 text-[12px] text-[var(--text-2)]">
            Top unmatched normative clauses from document extraction requiring optional rule authoring:
          </p>
          <div className="mt-3 space-y-2">
            {unmatchedTop.map((u) => (
              <button
                key={`${u.docId}-${u.clauseId}`}
                type="button"
                onClick={() => openSourceViewer({ doc_id: u.docId, clause_id: u.clauseId, page: u.page })}
                className="flex w-full items-start justify-between gap-2 rounded-[10px] border border-[var(--border)] bg-[var(--surface-2)] p-2.5 text-left hover:border-[var(--border-strong)] cursor-pointer"
              >
                <div className="min-w-0">
                  <div className="font-mono text-[11px] text-[var(--warning)]">
                    {u.docId} · Cl. {u.clauseId} (p.{u.page})
                  </div>
                  <div className="truncate text-[12px] text-[var(--text-2)]">{u.text}</div>
                </div>
                <ArrowRight className="mt-1 h-3.5 w-3.5 shrink-0 text-[var(--text-3)]" />
              </button>
            ))}
            {unmatchedTop.length === 0 && (
              <div className="rounded-[10px] border border-[var(--border)] bg-[var(--surface-2)] p-3 text-[12px] text-[var(--success)]">
                All evaluable clauses produced KB items.
              </div>
            )}
          </div>
        </Card>
      </div>
      </>
      )}
    </div>
  )
}
