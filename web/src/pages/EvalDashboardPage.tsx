import { useEffect, useState } from 'react'
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid } from 'recharts'
import { Play } from 'lucide-react'
import { api } from '../api/client'
import type { EvalResults } from '../types/clausio'

export function EvalDashboardPage() {
  const [data, setData] = useState<EvalResults | null>(null)
  const [running, setRunning] = useState(false)

  useEffect(() => {
    void api.getEvalResults().then(setData)
  }, [])

  const runNow = async () => {
    setRunning(true)
    try {
      setData(await api.runEval())
    } finally {
      setRunning(false)
    }
  }

  const chartData =
    data?.categories.map((c) => ({
      name: c.category,
      accuracyPct: Math.round(c.accuracy * 100),
      latencyMs: c.mean_latency_ms,
    })) ?? []

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between rounded-xl border border-slate-800 bg-slate-900/60 p-4">
        <div>
          <h2 className="text-sm font-semibold">Evaluation Dashboard (Core Pipeline, LLM Disabled)</h2>
          <p className="text-xs text-slate-400">
            Deterministic benchmark across all 126 gold questions and 12 reasoning categories
          </p>
        </div>
        <button
          type="button"
          disabled={running}
          onClick={() => void runNow()}
          className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-2 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
        >
          <Play className="w-3.5 h-3.5" /> {running ? 'Running...' : 'Run Evaluation'}
        </button>
      </div>

      {data && (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
              <div className="text-xs text-slate-400">Gold Questions</div>
              <div className="mt-1 text-2xl font-bold text-white">{data.total_questions}</div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
              <div className="text-xs text-slate-400">Overall Accuracy</div>
              <div className="mt-1 text-2xl font-bold text-emerald-400">
                {(data.overall_accuracy * 100).toFixed(1)}%
              </div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
              <div className="text-xs text-slate-400">Unanswerable Abstention</div>
              <div className="mt-1 text-2xl font-bold text-indigo-400">
                {(data.abstention_rate_on_unanswerable * 100).toFixed(1)}%
              </div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
              <div className="text-xs text-slate-400">Mean Latency</div>
              <div className="mt-1 text-2xl font-bold text-sky-400">{data.mean_latency_ms} ms</div>
            </div>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 h-72">
            <h3 className="text-xs font-semibold text-slate-300 mb-2">Accuracy (%) by Category</h3>
            <ResponsiveContainer width="100%" height="90%">
              <BarChart data={chartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="name" tick={{ fill: '#94a3b8', fontSize: 10 }} angle={-20} textAnchor="end" height={55} />
                <YAxis tick={{ fill: '#94a3b8', fontSize: 10 }} domain={[0, 100]} />
                <Tooltip contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155', color: '#fff' }} />
                <Bar dataKey="accuracyPct" fill="#10b981" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/60 overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="bg-slate-950 text-slate-300">
                <tr>
                  <th className="px-4 py-2.5">Category</th>
                  <th className="px-4 py-2.5">Passed / Total</th>
                  <th className="px-4 py-2.5">Accuracy</th>
                  <th className="px-4 py-2.5">Mean Latency</th>
                </tr>
              </thead>
              <tbody>
                {data.categories.map((c) => (
                  <tr key={c.category} className="border-t border-slate-800">
                    <td className="px-4 py-2 font-mono text-indigo-300">{c.category}</td>
                    <td className="px-4 py-2">{c.passed} / {c.total}</td>
                    <td className="px-4 py-2">{(c.accuracy * 100).toFixed(1)}%</td>
                    <td className="px-4 py-2">{c.mean_latency_ms} ms</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  )
}
