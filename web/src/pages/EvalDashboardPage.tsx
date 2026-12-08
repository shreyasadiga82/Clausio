import { BarChart3, Download, Play } from 'lucide-react'
import { useMemo, useState } from 'react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip as ReTooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { api } from '../api/client'
import { DataTable, type ColumnDef } from '../components/ui/DataDisplay'
import { EmptyState, ErrorState, Skeleton } from '../components/ui/Overlays'
import { Badge, Button, Card, MetricCard, Select } from '../components/ui/Primitives'
import { useClausio } from '../context/ClausioContext'

export function EvalDashboardPage() {
  const { evalResults, refreshWorkspace, pushToast } = useClausio()
  const [running, setRunning] = useState(false)
  const [progress, setProgress] = useState(0)
  const [catFilter, setCatFilter] = useState('all')
  const [error, setError] = useState<string | null>(null)

  const handleRunEval = async () => {
    setRunning(true)
    setError(null)
    setProgress(25)
    const timer = window.setInterval(() => {
      setProgress((p) => (p < 85 ? p + 12 : p))
    }, 350)
    try {
      await api.runEval()
      await refreshWorkspace()
      setProgress(100)
      pushToast({ title: 'Evaluation completed (LLM disabled)', variant: 'success' })
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Evaluation run failed')
    } finally {
      window.clearInterval(timer)
      setRunning(false)
    }
  }

  const catChart = useMemo(
    () =>
      (evalResults?.categories || []).map((c) => ({
        category: c.category,
        accuracy: Math.round(c.accuracy * 1000) / 10,
        latency: c.mean_latency_ms,
      })),
    [evalResults],
  )

  const ablationChart = useMemo(
    () =>
      (evalResults?.ablation || []).map((a) => ({
        variant: a.code,
        label: a.short,
        accuracy: Math.round(a.accuracy * 1000) / 10,
      })),
    [evalResults],
  )

  const scalabilityChart = useMemo(
    () =>
      (evalResults?.scalability || []).map((s) => ({
        rules: `${s.rules.toLocaleString()}`,
        query_ms: s.query_ms,
        build_ms: s.build_ms,
      })),
    [evalResults],
  )

  const failures = useMemo(() => {
    const raw = evalResults?.failures || []
    if (catFilter === 'all') return raw
    return raw.filter((f) => f.category === catFilter)
  }, [evalResults, catFilter])

  const catOptions = [
    { value: 'all', label: `All categories (${evalResults?.failures.length ?? 0} failures)` },
    ...(evalResults?.categories || []).map((c) => ({
      value: c.category,
      label: c.category,
    })),
  ]

  type FailureRow = NonNullable<typeof evalResults>['failures'][number]
  const columns: ColumnDef<FailureRow>[] = [
    {
      key: 'id',
      header: 'ID',
      sortValue: (r) => r.id,
      render: (r) => <span className="font-mono text-[12px] text-[var(--accent)]">{r.id}</span>,
    },
    {
      key: 'category',
      header: 'Category',
      sortValue: (r) => r.category,
      render: (r) => <Badge tone="neutral" mono>{r.category}</Badge>,
    },
    {
      key: 'question',
      header: 'Question',
      render: (r) => <span className="text-[12px] text-[var(--text-1)]">{r.question}</span>,
    },
    {
      key: 'actual',
      header: 'Root Cause / Actual',
      render: (r) => (
        <span className="font-mono text-[11px] text-[var(--warning)]">
          {r.reason || `${r.actual_verdict || ''}: ${r.actual_answer || ''}`}
        </span>
      ),
    },
  ]

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold tracking-[-0.02em] text-[var(--text-1)]">
            Evaluation Dashboard
          </h1>
          <p className="text-[12px] text-[var(--text-3)]">
            Deterministic gold benchmark, ablation study, scalability curve, and failure explorer (LLM: OFF).
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <a
            href={api.reportPackUrl}
            download="clausio_eval_report_pack.zip"
            className="inline-flex h-9 items-center gap-2 rounded-[12px] border border-[var(--border)] bg-[var(--surface-2)] px-3.5 text-[13px] font-medium text-[var(--text-1)] hover:border-[var(--border-strong)]"
          >
            <Download className="h-3.5 w-3.5" /> Download Report Pack
          </a>
          <Button variant="primary" loading={running} onClick={handleRunEval}>
            <Play className="h-3.5 w-3.5" /> Run Evaluation
          </Button>
        </div>
      </div>

      {running && (
        <div className="surface-card p-3">
          <div className="mb-1 flex justify-between font-mono text-[11px] text-[var(--text-2)]">
            <span>Evaluating 126 gold questions without LLM...</span>
            <span>{progress}%</span>
          </div>
          <div className="h-1.5 overflow-hidden rounded-full bg-[var(--surface-3)]">
            <div className="h-full bg-[var(--accent)] transition-all duration-300" style={{ width: `${progress}%` }} />
          </div>
        </div>
      )}

      {error && <ErrorState message={error} onRetry={handleRunEval} />}

      {!evalResults ? (
        <Skeleton className="h-64" />
      ) : evalResults.evaluated === false ? (
        <EmptyState
          icon={<BarChart3 className="h-5 w-5" />}
          title="No evaluation run executed yet"
          description="Evaluation starts blank with zero preloaded scores. Click Run Evaluation to benchmark deterministic precision, recall, abstention, and latency over the gold verification suite."
          action={
            <Button variant="primary" loading={running} onClick={handleRunEval}>
              <Play className="h-3.5 w-3.5" /> Run Evaluation
            </Button>
          }
        />
      ) : (
        <>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <MetricCard
              label="Strict Dev Accuracy"
              value={evalResults.overall_accuracy * 100}
              decimals={1}
              suffix="%"
              icon={<BarChart3 className="h-4 w-4" />}
              dotTone="success"
              sublabel={evalResults.accuracy_ci_95 ? `95% CI [${(evalResults.accuracy_ci_95[0] * 100).toFixed(1)}%, ${(evalResults.accuracy_ci_95[1] * 100).toFixed(1)}%]` : undefined}
            />
            <MetricCard
              label="Abstention Recall"
              value={evalResults.abstention_rate_on_unanswerable * 100}
              decimals={1}
              suffix="%"
              icon={<BarChart3 className="h-4 w-4" />}
              dotTone="accent"
              sublabel={evalResults.clause_f1 !== undefined ? `Clause F1: ${evalResults.clause_f1.toFixed(3)}` : undefined}
            />
            <MetricCard
              label="Wrong-Confident Rate"
              value={(evalResults.wrong_confident_rate ?? 0) * 100}
              decimals={2}
              suffix="%"
              icon={<BarChart3 className="h-4 w-4" />}
              dotTone="info"
              sublabel={`Mean latency: ${evalResults.mean_latency_ms.toFixed(1)} ms`}
            />
            <MetricCard
              label="Evaluated Gold Questions"
              value={evalResults.total_questions}
              icon={<BarChart3 className="h-4 w-4" />}
              dotTone="success"
              sublabel="Strict Scorer v2 (LLM disabled)"
            />
          </div>

          {evalResults.splits && (
            <Card>
              <h2 className="mb-3 text-[14px] font-semibold">Three-Split Generalization Matrix (Dev / Held-Out / Paraphrase)</h2>
              <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
                {(['dev', 'heldout', 'paraphrase'] as const).map((sk) => {
                  const sp = evalResults.splits?.[sk]
                  if (!sp) return null
                  return (
                    <div key={sk} className="rounded-[12px] border border-[var(--border)] bg-[var(--surface-2)] p-3">
                      <div className="flex items-center justify-between">
                        <span className="font-mono text-[12px] font-semibold uppercase text-[var(--accent)]">{sp.split}</span>
                        <Badge tone="neutral" mono>{sp.total_questions} Qs</Badge>
                      </div>
                      <div className="mt-2 font-mono text-[22px] font-semibold text-[var(--text-1)]">
                        {(sp.overall_accuracy * 100).toFixed(1)}%
                      </div>
                      <div className="mt-1 space-y-0.5 text-[11px] text-[var(--text-3)]">
                        <div>95% CI: [{(sp.accuracy_ci_95[0] * 100).toFixed(1)}%, {(sp.accuracy_ci_95[1] * 100).toFixed(1)}%]</div>
                        <div>Clause F1: {sp.clause_f1.toFixed(3)} | Wrong-Conf: {(sp.wrong_confident_rate * 100).toFixed(2)}%</div>
                      </div>
                    </div>
                  )
                })}
              </div>
            </Card>
          )}

          {/* Category + Ablation Charts */}
          <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
            <Card>
              <h2 className="mb-3 text-[14px] font-semibold">Accuracy by Question Category (%)</h2>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={catChart} margin={{ top: 8, right: 8, left: -16, bottom: 28 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                    <XAxis
                      dataKey="category"
                      angle={-25}
                      textAnchor="end"
                      interval={0}
                      height={54}
                      tick={{ fill: 'var(--text-3)', fontSize: 10 }}
                    />
                    <YAxis domain={[0, 100]} tick={{ fill: 'var(--text-3)', fontSize: 11 }} />
                    <ReTooltip
                      contentStyle={{
                        backgroundColor: 'var(--surface-2)',
                        border: '1px solid var(--border-strong)',
                        borderRadius: '10px',
                        fontSize: '12px',
                      }}
                    />
                    <Bar dataKey="accuracy" fill="var(--accent)" radius={[5, 5, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Card>

            <Card>
              <h2 className="mb-3 text-[14px] font-semibold">Component Ablation Comparison (%)</h2>
              <div className="h-64">
                {ablationChart.length > 0 ? (
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={ablationChart} margin={{ top: 8, right: 8, left: -16, bottom: 20 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                      <XAxis dataKey="label" tick={{ fill: 'var(--text-3)', fontSize: 10 }} interval={0} angle={-15} textAnchor="end" height={45} />
                      <YAxis domain={[0, 100]} tick={{ fill: 'var(--text-3)', fontSize: 11 }} />
                      <ReTooltip
                        contentStyle={{
                          backgroundColor: 'var(--surface-2)',
                          border: '1px solid var(--border-strong)',
                          borderRadius: '10px',
                          fontSize: '12px',
                        }}
                      />
                      <Bar dataKey="accuracy" fill="var(--info)" radius={[5, 5, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                ) : (
                  <div className="flex h-full items-center justify-center text-[12px] text-[var(--text-3)]">
                    Run `python -m eval.run_eval` to populate full ablation comparison rows.
                  </div>
                )}
              </div>
            </Card>
          </div>

          {/* Scalability + Failure Explorer */}
          <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
            <Card className="lg:col-span-5">
              <h2 className="mb-3 text-[14px] font-semibold">Warm Query Latency vs KB Size (ms)</h2>
              <div className="h-56">
                {scalabilityChart.length > 0 ? (
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={scalabilityChart}>
                      <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                      <XAxis dataKey="rules" tick={{ fill: 'var(--text-3)', fontSize: 11 }} />
                      <YAxis tick={{ fill: 'var(--text-3)', fontSize: 11 }} />
                      <ReTooltip
                        contentStyle={{
                          backgroundColor: 'var(--surface-2)',
                          border: '1px solid var(--border-strong)',
                          borderRadius: '10px',
                          fontSize: '12px',
                        }}
                      />
                      <Line type="monotone" dataKey="query_ms" stroke="var(--success)" strokeWidth={2} />
                    </LineChart>
                  </ResponsiveContainer>
                ) : (
                  <div className="flex h-full items-center justify-center text-[12px] text-[var(--text-3)]">
                    Run `python -m eval.run_eval` to view 100..100k rule scalability data.
                  </div>
                )}
              </div>
            </Card>

            <Card className="space-y-3 lg:col-span-7">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-[14px] font-semibold">Failure Explorer</h2>
                <Select value={catFilter} onValueChange={setCatFilter} options={catOptions} />
              </div>
              <DataTable
                rows={failures}
                columns={columns}
                rowKey={(r, i) => `${r.id}-${i}`}
                height={230}
                emptyLabel="Zero failures recorded for the selected category."
              />
            </Card>
          </div>
        </>
      )}
    </div>
  )
}
