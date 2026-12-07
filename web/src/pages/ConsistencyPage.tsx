import { CheckCircle2, Code2, FileText, RefreshCw, ShieldAlert } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { api } from '../api/client'
import type { RouteKey } from '../components/CommandPalette'
import { ThresholdBar } from '../components/ui/DataDisplay'
import { EmptyState, ErrorState, Skeleton } from '../components/ui/Overlays'
import { Badge, Button, Card } from '../components/ui/Primitives'
import { useClausio } from '../context/ClausioContext'
import type { ConsistencyReport } from '../types/clausio'

export function ConsistencyPage({
  onOpenRule,
  onNavigate,
}: {
  onOpenRule: (ruleId: string) => void
  onNavigate: (r: RouteKey) => void
}) {
  const { kb, openSourceViewer, pushToast, refreshWorkspace } = useClausio()
  const [report, setReport] = useState<ConsistencyReport | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [resolving, setResolving] = useState(false)

  const runAudit = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const r = await api.getConsistency()
      setReport(r)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Consistency audit failed')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void runAudit()
  }, [runAudit])

  const handleResolveRule = async (ruleIds: string[], action: 'priority' | 'exception') => {
    if (ruleIds.length === 0) return
    setResolving(true)
    try {
      const { dsl_text } = await api.getRules()
      const targetId = ruleIds[ruleIds.length - 1]
      const baseId = ruleIds[0]
      const currentTarget = kb?.rules.find((r) => r.id === targetId)
      const currentBase = kb?.rules.find((r) => r.id === baseId)
      const newPrio = Math.max((currentTarget?.priority ?? 5) + 2, (currentBase?.priority ?? 5) + 2)

      const lines = dsl_text.split('\n')
      let changed = false
      const updated = lines
        .map((ln) => {
          if (!ln.startsWith(`rule ${targetId} `)) return ln
          changed = true
          let next = /priority=\d+/.test(ln)
            ? ln.replace(/priority=\d+/, `priority=${newPrio}`)
            : ln.replace(`rule ${targetId} `, `rule ${targetId} priority=${newPrio} `)
          if (action === 'exception' && baseId && baseId !== targetId && !next.includes('exception_of=')) {
            next = next.replace(/:$/, ` exception_of=${baseId}:`)
          }
          return next
        })
        .join('\n')

      if (!changed) {
        pushToast({ title: `Rule ${targetId} not editable via DSL`, variant: 'warning' })
        return
      }
      await api.updateRules(updated, true)
      await refreshWorkspace()
      await runAudit()
      pushToast({
        title:
          action === 'exception'
            ? `Marked ${targetId} as exception of ${baseId} (priority=${newPrio})`
            : `Elevated ${targetId} priority to ${newPrio}`,
        variant: 'success',
      })
    } catch (e) {
      pushToast({
        title: 'Resolution failed',
        description: e instanceof Error ? e.message : 'Unable to update rule',
        variant: 'danger',
      })
    } finally {
      setResolving(false)
    }
  }

  const counts = {
    total: report?.issues.length ?? 0,
    critical: report?.issues.filter((i) => i.severity === 'critical').length ?? 0,
    high: report?.issues.filter((i) => i.severity === 'high').length ?? 0,
    medium: report?.issues.filter((i) => i.severity === 'medium').length ?? 0,
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold tracking-[-0.02em] text-[var(--text-1)]">
            Consistency Center
          </h1>
          <p className="text-[12px] text-[var(--text-3)]">
            Detects contradictions, overlapping numeric thresholds, dead rules, cycles, and undefined predicates.
          </p>
        </div>
        <Button variant="primary" size="sm" loading={loading} onClick={runAudit}>
          <RefreshCw className="h-3.5 w-3.5" /> Run Analysis
        </Button>
      </div>

      {/* Severity Summary Strip */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {[
          ['Total Issues', counts.total, 'neutral'],
          ['Critical Contradictions', counts.critical, 'danger'],
          ['High Overlapping', counts.high, 'warning'],
          ['Medium / Advisory', counts.medium, 'info'],
        ].map(([label, val, tone]) => (
          <Card key={String(label)} className="flex items-center justify-between p-4">
            <span className="text-[12px] text-[var(--text-2)]">{label}</span>
            <Badge tone={tone as 'neutral' | 'danger' | 'warning' | 'info'} mono>
              {val}
            </Badge>
          </Card>
        ))}
      </div>

      {error && <ErrorState message={error} onRetry={runAudit} />}
      {loading && !report && <Skeleton className="h-48" />}

      {report && report.issues.length === 0 && (
        <EmptyState
          icon={<CheckCircle2 className="h-5 w-5 text-[var(--success)]" />}
          title="No consistency issues detected"
          description="All active rules and facts passed contradiction, cycle, and threshold-overlap checks."
        />
      )}

      <div className="space-y-3">
        {report?.issues.map((issue, idx) => (
          <Card key={`${issue.category}-${idx}`} className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <ShieldAlert
                  className={`h-4 w-4 ${
                    issue.severity === 'critical'
                      ? 'text-[var(--danger)]'
                      : 'text-[var(--warning)]'
                  }`}
                />
                <span className="text-[14px] font-semibold text-[var(--text-1)]">
                  {issue.category.replace(/_/g, ' ')}
                </span>
                <Badge
                  tone={
                    issue.severity === 'critical'
                      ? 'danger'
                      : issue.severity === 'high'
                        ? 'warning'
                        : 'info'
                  }
                  mono
                >
                  {issue.severity}
                </Badge>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                {issue.rule_ids[0] && (
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => {
                      onOpenRule(issue.rule_ids[0])
                      onNavigate('rules')
                    }}
                  >
                    <Code2 className="h-3.5 w-3.5" /> Edit in Rule Studio
                  </Button>
                )}
                {issue.rule_ids.length >= 1 && (
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={resolving}
                    onClick={() => void handleResolveRule(issue.rule_ids, 'priority')}
                  >
                    Set Priority
                  </Button>
                )}
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={resolving}
                  onClick={() => void handleResolveRule(issue.rule_ids, 'exception')}
                >
                  Mark Exception
                </Button>
              </div>
            </div>

            <p className="text-[13px] text-[var(--text-2)]">{issue.message}</p>

            {/* Mini threshold overlap timeline if numeric comparison mentioned */}
            {(issue.category.includes('overlap') || issue.message.includes('>=')) && (
              <ThresholdBar
                domainMin={0}
                domainMax={100}
                feasibleMin={50}
                feasibleMax={85}
                unit=""
                label="Overlapping rule trigger domain"
              />
            )}

            {/* Side-by-side conflicting clauses */}
            {issue.sources.length > 0 && (
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                {issue.sources.map((src, sIdx) => (
                  <button
                    key={sIdx}
                    type="button"
                    onClick={() => openSourceViewer(src)}
                    className="rounded-[12px] border border-[var(--border)] bg-[var(--surface-2)] p-3 text-left hover:border-[var(--accent)] cursor-pointer"
                  >
                    <div className="flex items-center justify-between font-mono text-[11px] text-[var(--accent)]">
                      <span className="inline-flex items-center gap-1">
                        <FileText className="h-3 w-3" /> {src.doc_id} · Cl. {src.clause_id}
                      </span>
                      <span>p.{src.page}</span>
                    </div>
                    <p className="mt-1.5 text-[12px] text-[var(--text-2)]">
                      {src.span_text || 'Click to open source document clause'}
                    </p>
                  </button>
                ))}
              </div>
            )}
          </Card>
        ))}
      </div>
    </div>
  )
}
