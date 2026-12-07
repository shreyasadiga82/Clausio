import { useEffect, useState } from 'react'
import { ExternalLink, Search } from 'lucide-react'
import { api } from '../api/client'
import { CytoscapeKBGraph } from '../components/CytoscapeKBGraph'
import type { KBView } from '../types/clausio'

interface Props {
  onNavigateToClause: (docId: string, clauseId: string) => void
}

export function KBExplorerPage({ onNavigateToClause }: Props) {
  const [kb, setKb] = useState<KBView | null>(null)
  const [showConcepts, setShowConcepts] = useState(true)
  const [showRules, setShowRules] = useState(true)
  const [showFacts, setShowFacts] = useState(true)
  const [search, setSearch] = useState('')
  const [selected, setSelected] = useState<{
    id: string
    label: string
    kind: string
    clause_id?: string
    doc_id?: string
    detail?: string
  } | null>(null)

  useEffect(() => {
    void api.getKB().then(setKb)
  }, [])

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800 bg-slate-900/60 p-4">
        <div className="flex flex-wrap items-center gap-4 text-xs">
          <label className="inline-flex items-center gap-1.5 cursor-pointer">
            <input type="checkbox" checked={showConcepts} onChange={(e) => setShowConcepts(e.target.checked)} />
            <span className="text-emerald-300 font-medium">Concepts ({kb?.concepts.length ?? 0})</span>
          </label>
          <label className="inline-flex items-center gap-1.5 cursor-pointer">
            <input type="checkbox" checked={showRules} onChange={(e) => setShowRules(e.target.checked)} />
            <span className="text-amber-300 font-medium">Rules ({kb?.rules.length ?? 0})</span>
          </label>
          <label className="inline-flex items-center gap-1.5 cursor-pointer">
            <input type="checkbox" checked={showFacts} onChange={(e) => setShowFacts(e.target.checked)} />
            <span className="text-sky-300 font-medium">Facts ({kb?.facts.length ?? 0})</span>
          </label>
        </div>

        <div className="relative">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
          <input
            type="text"
            aria-label="Filter KB graph nodes"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter nodes..."
            className="rounded-lg border border-slate-700 bg-slate-950 pl-9 pr-3 py-1.5 text-xs text-slate-100 focus:outline-none focus:border-indigo-500"
          />
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="lg:col-span-2">
          {kb ? (
            <CytoscapeKBGraph
              kb={kb}
              showConcepts={showConcepts}
              showRules={showRules}
              showFacts={showFacts}
              searchQuery={search}
              onSelectNode={setSelected}
            />
          ) : (
            <div className="h-[520px] flex items-center justify-center rounded-xl border border-slate-800 text-sm text-slate-400">
              Loading Knowledge Base graph...
            </div>
          )}
        </div>

        <aside className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-3">
          <h2 className="text-sm font-semibold">Node Inspector</h2>
          {selected ? (
            <div className="space-y-2 text-xs">
              <div className="rounded-lg bg-slate-950 p-3 border border-slate-800">
                <span className="uppercase tracking-wider text-[10px] text-indigo-400 font-bold">
                  {selected.kind}
                </span>
                <p className="mt-1 font-mono text-sm text-white">{selected.label}</p>
                {selected.detail && <p className="mt-2 text-slate-300">{selected.detail}</p>}
              </div>
              {selected.clause_id && selected.doc_id && (
                <button
                  type="button"
                  onClick={() => onNavigateToClause(selected.doc_id!, selected.clause_id!)}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-2 text-xs font-medium text-white hover:bg-indigo-500"
                >
                  <ExternalLink className="w-3.5 h-3.5" />
                  Jump to {selected.doc_id} Clause {selected.clause_id}
                </button>
              )}
            </div>
          ) : (
            <p className="text-xs text-slate-400">
              Click any node in the graph to inspect its rule, ontology synonyms, or jump to its source clause.
            </p>
          )}
        </aside>
      </div>
    </div>
  )
}
