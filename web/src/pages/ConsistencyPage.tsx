import { useEffect, useState } from 'react'
import { AlertCircle, CheckCircle2, FileText, RefreshCw } from 'lucide-react'
import { api } from '../api/client'
import type { ConsistencyReport } from '../types/clausio'

interface Props {
  onNavigateToClause: (docId: string, clauseId: string) => void
}

const SEV_STYLE: Record<string, string> = {
  critical: 'border-rose-500/40 bg-rose-500/10 text-rose-300',
  high: 'border-amber-500/40 bg-amber-500/10 text-amber-300',
  medium: 'border-yellow-500/30 bg-yellow-500/10 text-yellow-300',
  low: 'border-slate-700 bg-slate-900 text-slate-300',
}

export function ConsistencyPage({ onNavigateToClause }: Props) {
  const [report, setReport] = useState<ConsistencyReport | null>(null)
  const [loading, setLoading] = useState(false)

  const load = async () => {
    setLoading(true)
    try {
      setReport(await api.getConsistency())
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
  }, [])

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between rounded-xl border border-slate-800 bg-slate-900/60 p-4">
        <div className="flex items-center gap-3">
          {report?.consistent ? (
            <CheckCircle2 className="w-6 h-6 text-emerald-400" />
          ) : (
            <AlertCircle className="w-6 h-6 text-rose-400" />
          )}
          <div>
            <h2 className="text-sm font-semibold">Knowledge Base Consistency Audit</h2>
            <p className="text-xs text-slate-400">
              Critical: {report?.stats.critical ?? 0} · High: {report?.stats.high ?? 0} · Medium:{' '}
              {report?.stats.medium ?? 0} · Low: {report?.stats.low ?? 0}
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          className="inline-flex items-center gap-1.5 rounded-lg bg-slate-800 px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-700"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} /> Re-scan KB
        </button>
      </div>

      <div className="space-y-3">
        {report?.issues.map((iss, idx) => (
          <div key={idx} className={`rounded-xl border p-4 space-y-2 ${SEV_STYLE[iss.severity] ?? SEV_STYLE.low}`}>
            <div className="flex items-center justify-between text-xs">
              <span className="font-bold uppercase tracking-wider">
                {iss.severity} · {iss.category}
              </span>
              <span className="font-mono">{iss.rule_ids.join(', ')}</span>
            </div>
            <p className="text-sm text-slate-100">{iss.message}</p>
            {iss.sources.length > 0 && (
              <div className="flex flex-wrap gap-2">
                {iss.sources.map((s, si) => (
                  <button
                    key={si}
                    type="button"
                    onClick={() => s.doc_id && s.clause_id && onNavigateToClause(s.doc_id, s.clause_id)}
                    className="inline-flex items-center gap-1 rounded bg-slate-950/70 px-2 py-1 text-xs text-indigo-300 hover:bg-indigo-500/20"
                  >
                    <FileText className="w-3 h-3" />
                    {api.formatCitationLabel(s)}
                  </button>
                ))}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  )
}
