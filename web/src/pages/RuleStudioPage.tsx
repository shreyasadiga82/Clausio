import { useEffect, useState } from 'react'
import { Check, Play, Save, X } from 'lucide-react'
import { api } from '../api/client'
import type { ExtractedItem, KBChangeEntry } from '../types/clausio'

export function RuleStudioPage() {
  const [dslText, setDslText] = useState('')
  const [kbVersion, setKbVersion] = useState(0)
  const [saveMsg, setSaveMsg] = useState('')
  const [testGoal, setTestGoal] = useState('?- exam_eligible(me, X).')
  const [testFacts, setTestFacts] = useState('student(me)\nattendance(me, 72)')
  const [testOutput, setTestOutput] = useState('')
  const [reviewItems, setReviewItems] = useState<ExtractedItem[]>([])
  const [history, setHistory] = useState<KBChangeEntry[]>([])

  const loadAll = async () => {
    const [rulesRes, kbRes, extRes] = await Promise.all([
      api.getRules(),
      api.getKB(),
      api.getExtractionReport(),
    ])
    setDslText(rulesRes.dsl_text)
    setKbVersion(rulesRes.version)
    setHistory(kbRes.history.slice(-15).reverse())
    const allItems: ExtractedItem[] = []
    for (const rep of Object.values(extRes)) {
      allItems.push(...rep.items)
    }
    setReviewItems(allItems.slice(0, 40))
  }

  useEffect(() => {
    void loadAll()
  }, [])

  const handleSave = async () => {
    setSaveMsg('')
    try {
      const res = await api.updateRules(dslText, false)
      setKbVersion(res.version)
      setSaveMsg(`Saved v${res.version} (${res.rules_count} rules). Validation passed.`)
      await loadAll()
    } catch (err) {
      setSaveMsg(`Validation/Syntax error: ${(err as Error).message}`)
    }
  }

  const handleTest = async () => {
    try {
      const factsList = testFacts
        .split('\n')
        .map((s) => s.trim())
        .filter(Boolean)
      const res = await api.testRule(dslText, testGoal, factsList)
      if (!res.valid_syntax) {
        setTestOutput(`Error: ${res.error}`)
      } else {
        setTestOutput(`Answer: ${res.answer}\nSolutions: ${JSON.stringify(res.solutions)}`)
      }
    } catch (err) {
      setTestOutput(`Error: ${(err as Error).message}`)
    }
  }

  const handleReview = async (id: string, action: 'accept' | 'reject') => {
    await api.reviewItem(id, action)
    await loadAll()
  }

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <section className="lg:col-span-2 rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-3">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-sm font-semibold">Rule DSL Editor (KB v{kbVersion})</h2>
              <p className="text-xs text-slate-400">Edit defeasible/strict rules with live static validation</p>
            </div>
            <button
              type="button"
              onClick={() => void handleSave()}
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500"
            >
              <Save className="w-3.5 h-3.5" /> Validate & Save
            </button>
          </div>
          <textarea
            aria-label="Rule DSL Editor"
            value={dslText}
            onChange={(e) => setDslText(e.target.value)}
            rows={16}
            className="w-full rounded-lg border border-slate-700 bg-slate-950 p-3 font-mono text-xs text-emerald-200 focus:outline-none focus:border-indigo-500"
          />
          {saveMsg && <p className="text-xs text-amber-300">{saveMsg}</p>}
        </section>

        <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-3">
          <h2 className="text-sm font-semibold">Test-a-Rule Sandbox</h2>
          <label className="block text-xs text-slate-400">
            Goal Query
            <input
              type="text"
              value={testGoal}
              onChange={(e) => setTestGoal(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-white"
            />
          </label>
          <label className="block text-xs text-slate-400">
            Test Facts (one per line)
            <textarea
              rows={4}
              value={testFacts}
              onChange={(e) => setTestFacts(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 p-2 font-mono text-xs text-white"
            />
          </label>
          <button
            type="button"
            onClick={() => void handleTest()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-500"
          >
            <Play className="w-3.5 h-3.5" /> Run Test Query
          </button>
          {testOutput && (
            <pre className="rounded-lg bg-slate-950 border border-slate-800 p-2.5 text-xs font-mono text-sky-300 whitespace-pre-wrap">
              {testOutput}
            </pre>
          )}
        </section>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-3 max-h-[340px] overflow-y-auto">
          <h2 className="text-sm font-semibold">Extraction Review Queue ({reviewItems.length})</h2>
          <div className="space-y-2">
            {reviewItems.map((it) => (
              <div
                key={it.id}
                className="flex items-center justify-between gap-2 rounded-lg border border-slate-800 bg-slate-950/60 px-3 py-2 text-xs"
              >
                <div className="min-w-0">
                  <div className="font-mono text-indigo-300 truncate">
                    {it.id} ({it.status})
                  </div>
                  <div className="text-slate-400 truncate">
                    Clause {it.clause_id} · Pattern {it.pattern_id} · conf {it.confidence}
                  </div>
                </div>
                <div className="flex items-center gap-1 shrink-0">
                  <button
                    type="button"
                    aria-label={`Accept ${it.id}`}
                    onClick={() => void handleReview(it.id, 'accept')}
                    className="rounded bg-emerald-600/20 p-1.5 text-emerald-300 hover:bg-emerald-600/40"
                  >
                    <Check className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    aria-label={`Reject ${it.id}`}
                    onClick={() => void handleReview(it.id, 'reject')}
                    className="rounded bg-rose-600/20 p-1.5 text-rose-300 hover:bg-rose-600/40"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        </section>

        <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-2 max-h-[340px] overflow-y-auto">
          <h2 className="text-sm font-semibold">KB Version History</h2>
          {history.map((h) => (
            <div key={`${h.version}-${h.item_id}`} className="rounded border border-slate-800 bg-slate-950/50 px-3 py-1.5 text-xs">
              <span className="font-mono text-emerald-400">v{h.version}</span> ·{' '}
              <span className="text-slate-300">{h.action}</span> ·{' '}
              <span className="text-slate-400">{h.summary}</span>
            </div>
          ))}
        </section>
      </div>
    </div>
  )
}
