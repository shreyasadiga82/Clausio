import { FileText } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api } from '../api/client'
import { useClausio } from '../context/ClausioContext'
import type { DocumentDetail } from '../types/clausio'
import { Drawer, ErrorState, Skeleton } from './ui/Overlays'
import { Badge } from './ui/Primitives'

function findSpanMatch(text: string, spanText?: string): { start: number; end: number } | null {
  const cleanSpan = (spanText || '').trim()
  if (!cleanSpan || cleanSpan.length < 4) return null
  const lowText = text.toLowerCase()
  const lowSpan = cleanSpan.toLowerCase()
  const exactIdx = lowText.indexOf(lowSpan)
  if (exactIdx >= 0) {
    return { start: exactIdx, end: exactIdx + cleanSpan.length }
  }
  // Fallback for multi-space or slightly clipped extracted spans
  const probe = lowSpan.slice(0, Math.min(48, lowSpan.length)).trim()
  if (probe.length >= 8) {
    const pIdx = lowText.indexOf(probe)
    if (pIdx >= 0) {
      return { start: pIdx, end: Math.min(text.length, pIdx + cleanSpan.length) }
    }
  }
  return null
}

function HighlightedClauseText({
  text,
  spanText,
  activeClause,
}: {
  text: string
  spanText?: string
  activeClause: boolean
}) {
  const match = activeClause ? findSpanMatch(text, spanText) : null
  if (!match) {
    return <p className="text-[13px] leading-relaxed text-[var(--text-1)]">{text}</p>
  }
  return (
    <p className="text-[13px] leading-relaxed text-[var(--text-1)]">
      {text.slice(0, match.start)}
      <mark
        id="clausio-highlighted-span"
        ref={(el) => {
          if (el) el.scrollIntoView({ block: 'center', behavior: 'smooth' })
        }}
        className="rounded bg-[var(--accent)]/25 px-1 py-0.5 font-medium text-[var(--accent)] ring-1 ring-[var(--accent)]/45"
      >
        {text.slice(match.start, match.end)}
      </mark>
      {text.slice(match.end)}
    </p>
  )
}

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

  const matchedAnySpan =
    Boolean(doc && sourceTarget?.spanText) &&
    Boolean(
      doc?.clauses.some(
        (c) =>
          c.id === sourceTarget?.clauseId && Boolean(findSpanMatch(c.text, sourceTarget?.spanText)),
      ),
    )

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
            {matchedAnySpan && (
              <Badge tone="accent" mono>
                Exact sentence highlighted
              </Badge>
            )}
          </div>

          {sourceTarget?.spanText && !matchedAnySpan && (
            <div className="rounded-[10px] border border-[var(--accent)]/30 bg-[var(--accent-soft)]/50 p-2.5 text-[12px] text-[var(--text-1)]">
              <div className="mb-1 font-mono text-[10px] uppercase tracking-wider text-[var(--accent)]">
                Cited Span
              </div>
              <mark id="clausio-highlighted-span" className="bg-transparent font-medium text-[var(--text-1)]">
                {sourceTarget.spanText}
              </mark>
            </div>
          )}

          <div className="space-y-2">
            {doc.clauses.map((c) => {
              const hit = sourceTarget?.clauseId === c.id
              const hasInlineSpan = hit && Boolean(findSpanMatch(c.text, sourceTarget?.spanText))
              return (
                <div
                  key={`${c.id}-${c.page}`}
                  id={hit ? 'clausio-highlighted-clause' : undefined}
                  ref={
                    hit && !hasInlineSpan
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
                  <HighlightedClauseText text={c.text} spanText={sourceTarget?.spanText} activeClause={hit} />
                </div>
              )
            })}
          </div>
        </div>
      )}
    </Drawer>
  )
}
