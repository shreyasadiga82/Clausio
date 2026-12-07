import { FileText } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api } from '../api/client'
import { useClausio } from '../context/ClausioContext'
import type { DocumentDetail } from '../types/clausio'
import { Drawer, ErrorState, Skeleton } from './ui/Overlays'
import { Badge } from './ui/Primitives'

export function SourceViewerDrawer() {
  const { sourceTarget, closeSourceViewer } = useClausio()
  const [doc, setDoc] = useState<DocumentDetail | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!sourceTarget?.docId) {
      setDoc(null)
      return
    }
    setLoading(true)
    setError(null)
    api
      .getDocument(sourceTarget.docId)
      .then((d) => setDoc(d))
      .catch((e) => setError(e instanceof Error ? e.message : 'Unable to load source document'))
      .finally(() => setLoading(false))
  }, [sourceTarget?.docId])

  return (
    <Drawer
      open={Boolean(sourceTarget)}
      onOpenChange={(v) => {
        if (!v) closeSourceViewer()
      }}
      title={doc ? doc.title : sourceTarget?.docId || 'Source Clause'}
      subtitle={
        sourceTarget?.clauseId
          ? `Clause ${sourceTarget.clauseId}${sourceTarget.page ? ` · Page ${sourceTarget.page}` : ''}`
          : undefined
      }
    >
      {loading && (
        <div className="space-y-3">
          <Skeleton className="h-6 w-2/3" />
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-24 w-full" />
        </div>
      )}
      {error && <ErrorState message={error} />}
      {!loading && !error && doc && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-2 text-[12px]">
            <Badge tone="neutral" mono>
              <FileText className="h-3 w-3" /> {doc.id}
            </Badge>
            <Badge tone="info" mono>
              {doc.pages} pages
            </Badge>
            <Badge tone="neutral" mono>
              {doc.clauses.length} clauses
            </Badge>
          </div>

          <div className="space-y-2">
            {doc.clauses.map((c) => {
              const hit = sourceTarget?.clauseId === c.id
              return (
                <div
                  key={`${c.id}-${c.page}`}
                  id={hit ? 'clausio-highlighted-clause' : undefined}
                  ref={
                    hit
                      ? (el) => {
                          if (el) el.scrollIntoView({ block: 'center', behavior: 'smooth' })
                        }
                      : undefined
                  }
                  className={`rounded-[12px] border p-3 transition-colors ${
                    hit
                      ? 'border-[var(--accent)] bg-[var(--accent-soft)]'
                      : 'border-[var(--border)] bg-[var(--surface-2)]'
                  }`}
                >
                  <div className="mb-1 flex items-center justify-between text-[11px]">
                    <span className="font-mono font-semibold text-[var(--accent)]">
                      Cl. {c.id}
                      {c.title ? ` — ${c.title}` : ''}
                    </span>
                    <span className="font-mono text-[var(--text-3)]">p.{c.page}</span>
                  </div>
                  <p className="text-[13px] leading-relaxed text-[var(--text-1)]">{c.text}</p>
                </div>
              )
            })}
          </div>
        </div>
      )}
    </Drawer>
  )
}
