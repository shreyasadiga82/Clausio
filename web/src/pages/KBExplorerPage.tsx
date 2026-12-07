import { BookOpen, FileText, Search } from 'lucide-react'
import { useMemo, useState } from 'react'
import { CytoscapeKBGraph } from '../components/CytoscapeKBGraph'
import { CodeBlock } from '../components/ui/DataDisplay'
import { Skeleton } from '../components/ui/Overlays'
import { Badge, Button, Card, Input, SegmentedControl } from '../components/ui/Primitives'
import { useClausio } from '../context/ClausioContext'

export function KBExplorerPage() {
  const { kb, documents, selectedDocId, openSourceViewer } = useClausio()
  const [search, setSearch] = useState('')
  const [tab, setTab] = useState<'rules' | 'facts' | 'concepts'>('rules')
  const [selectedId, setSelectedId] = useState<string | null>(null)

  const filteredItems = useMemo(() => {
    if (!kb) return []
    const q = search.trim().toLowerCase()
    if (tab === 'rules') {
      return kb.rules
        .filter((r) => selectedDocId === 'all' || r.source?.doc_id === selectedDocId || r.origin === 'curated')
        .filter((r) => !q || r.id.toLowerCase().includes(q) || r.head.predicate.toLowerCase().includes(q))
        .map((r) => ({
          id: r.id,
          title: r.id,
          pred: r.head.predicate,
          sub: `${r.head.predicate} · p${r.priority} · Cl. ${r.source?.clause_id || '?'}`,
          raw: r,
          source: r.source,
        }))
    }
    if (tab === 'facts') {
      return kb.facts
        .filter((f) => selectedDocId === 'all' || f.source?.doc_id === selectedDocId)
        .filter((f) => !q || f.id.toLowerCase().includes(q) || f.predicate.toLowerCase().includes(q))
        .map((f) => ({
          id: f.id,
          title: f.predicate,
          pred: f.predicate,
          sub: `${f.id} · Cl. ${f.source?.clause_id || '?'}`,
          raw: f,
          source: f.source,
        }))
    }
    return kb.concepts
      .filter((c) => !q || c.id.toLowerCase().includes(q) || c.label.toLowerCase().includes(q))
      .map((c) => ({
        id: c.id,
        title: c.label,
        pred: c.predicate || c.id,
        sub: `${c.predicate || c.id} (${c.value_type})`,
        raw: c,
        source: null,
      }))
  }, [kb, search, tab, selectedDocId])

  const selectedItem =
    filteredItems.find((x) => x.id === selectedId) || filteredItems[0] || null

  const usageCount = useMemo(() => {
    if (!kb || !selectedItem) return 0
    return kb.rules.filter(
      (r) =>
        r.head.predicate === selectedItem.pred ||
        r.exception_of === selectedItem.id ||
        r.body.some((lit) => (lit.atom as { predicate?: string } | undefined)?.predicate === selectedItem.pred),
    ).length
  }, [kb, selectedItem])

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold tracking-[-0.02em] text-[var(--text-1)]">
            Knowledge Base Explorer
          </h1>
          <p className="text-[12px] text-[var(--text-3)]">
            {documents.length} documents · {kb?.concepts.length ?? 0} concepts · {kb?.rules.length ?? 0} rules · {kb?.facts.length ?? 0} facts
          </p>
        </div>
        <div className="flex items-center gap-2">
          <div className="relative w-64">
            <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-[var(--text-3)]" />
            <Input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Filter predicate, rule, or concept..."
              className="pl-8"
            />
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* Left Tree / Item List */}
        <Card className="flex h-[580px] flex-col p-3.5 lg:col-span-3">
          <SegmentedControl
            value={tab}
            onChange={setTab}
            ariaLabel="Filter KB item type"
            options={[
              { value: 'rules', label: `Rules (${kb?.rules.length ?? 0})` },
              { value: 'facts', label: `Facts (${kb?.facts.length ?? 0})` },
              { value: 'concepts', label: 'Concepts' },
            ]}
          />

          <div className="mt-3 flex-1 space-y-1.5 overflow-y-auto pr-1">
            {filteredItems.slice(0, 120).map((it) => {
              const active = selectedItem?.id === it.id
              return (
                <button
                  key={it.id}
                  type="button"
                  onClick={() => setSelectedId(it.id)}
                  className={`w-full rounded-[10px] border p-2.5 text-left transition-colors cursor-pointer ${
                    active
                      ? 'border-[var(--accent)] bg-[var(--accent-soft)]'
                      : 'border-[var(--border)] bg-[var(--surface-2)] hover:border-[var(--border-strong)]'
                  }`}
                >
                  <div className="truncate font-mono text-[12px] font-medium text-[var(--text-1)]">
                    {it.title}
                  </div>
                  <div className="truncate text-[11px] text-[var(--text-3)]">{it.sub}</div>
                </button>
              )
            })}
          </div>
        </Card>

        {/* Center Cytoscape Graph */}
        <div className="lg:col-span-6">
          {kb ? (
            <CytoscapeKBGraph
              kb={kb}
              height="540px"
              searchQuery={search}
              filterDocId={selectedDocId}
              onSelectNode={(n) => setSelectedId(n.id)}
            />
          ) : (
            <Skeleton className="h-[540px]" />
          )}
        </div>

        {/* Right Detail Panel */}
        <Card className="flex h-[580px] flex-col justify-between p-4 lg:col-span-3">
          {selectedItem ? (
            <div className="flex h-full flex-col gap-3 overflow-hidden">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="flex items-center gap-2">
                    <Badge tone="accent" mono>
                      {tab.slice(0, -1)}
                    </Badge>
                    <Badge tone="neutral" mono>
                      used in {usageCount} rules
                    </Badge>
                  </div>
                  <h2 className="mt-1.5 font-mono text-[14px] font-semibold text-[var(--text-1)] break-all">
                    {selectedItem.title}
                  </h2>
                </div>
              </div>

              {selectedItem.source?.clause_id && (
                <div className="rounded-[10px] border border-[var(--border)] bg-[var(--surface-2)] p-3 text-[12px]">
                  <div className="font-mono text-[11px] text-[var(--accent)]">
                    {selectedItem.source.doc_id} · Cl. {selectedItem.source.clause_id} (p.
                    {selectedItem.source.page})
                  </div>
                  {selectedItem.source.span_text && (
                    <p className="mt-1 text-[var(--text-2)]">{selectedItem.source.span_text}</p>
                  )}
                  <Button
                    size="sm"
                    variant="secondary"
                    className="mt-2.5 w-full"
                    onClick={() => selectedItem.source && openSourceViewer(selectedItem.source)}
                  >
                    <FileText className="h-3.5 w-3.5" /> Open Source Clause
                  </Button>
                </div>
              )}

              <div className="min-h-0 flex-1 overflow-auto">
                <CodeBlock
                  code={JSON.stringify(selectedItem.raw, null, 2)}
                  language="json"
                  maxHeight="340px"
                />
              </div>
            </div>
          ) : (
            <div className="flex h-full flex-col items-center justify-center text-center text-[12px] text-[var(--text-3)]">
              <BookOpen className="mb-2 h-5 w-5" />
              Select any node or item to inspect its schema JSON and provenance.
            </div>
          )}
        </Card>
      </div>
    </div>
  )
}
