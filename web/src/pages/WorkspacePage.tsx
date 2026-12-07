import { useEffect, useState } from 'react'
import { FileText, Table as TableIcon, Upload, AlertTriangle } from 'lucide-react'
import { api } from '../api/client'
import type { DocumentDetail, DocumentSummary } from '../types/clausio'

interface Props {
  activeDocId: string | null
  highlightClauseId: string | null
  onSelectDoc: (docId: string) => void
  onUploaded: () => void
}

export function WorkspacePage({ activeDocId, highlightClauseId, onSelectDoc, onUploaded }: Props) {
  const [docs, setDocs] = useState<DocumentSummary[]>([])
  const [detail, setDetail] = useState<DocumentDetail | null>(null)
  const [uploading, setUploading] = useState(false)
  const [statusMsg, setStatusMsg] = useState('')
  const [dragOver, setDragOver] = useState(false)

  const loadDocs = async () => {
    const list = await api.getDocuments()
    setDocs(list)
    const target = activeDocId || list[0]?.id
    if (target) {
      const d = await api.getDocument(target)
      setDetail(d)
    }
  }

  useEffect(() => {
    void loadDocs()
  }, [activeDocId])

  const handleFile = async (file: File) => {
    setUploading(true)
    setStatusMsg(`Ingesting & extracting ${file.name}...`)
    try {
      const res = await api.uploadDocument(file)
      setDetail(res.document)
      onSelectDoc(res.document.id)
      onUploaded()
      setStatusMsg(
        `Loaded ${res.document.title}: ${res.extraction.rules_count} rules, ${res.extraction.facts_count} facts (coverage ${res.extraction.coverage.clause_coverage_pct}%).`,
      )
      await loadDocs()
    } catch (err) {
      setStatusMsg(`Upload error: ${(err as Error).message}`)
    } finally {
      setUploading(false)
    }
  }

  return (
    <div className="space-y-6">
      <div
        onDragOver={(e) => {
          e.preventDefault()
          setDragOver(true)
        }}
        onDragLeave={() => setDragOver(false)}
        onDrop={(e) => {
          e.preventDefault()
          setDragOver(false)
          const f = e.dataTransfer.files[0]
          if (f) void handleFile(f)
        }}
        className={`rounded-2xl border-2 border-dashed p-6 text-center transition ${
          dragOver ? 'border-emerald-400 bg-emerald-500/10' : 'border-slate-700 bg-slate-900/50'
        }`}
      >
        <Upload className="mx-auto h-8 w-8 text-emerald-400" />
        <p className="mt-2 text-sm font-medium">
          Drag & drop a policy document (.docx, .pdf, .txt) or choose a file
        </p>
        <label className="mt-3 inline-block cursor-pointer rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-500">
          {uploading ? 'Processing...' : 'Select Document'}
          <input
            type="file"
            accept=".docx,.pdf,.txt,.md"
            className="sr-only"
            onChange={(e) => {
              const f = e.target.files?.[0]
              if (f) void handleFile(f)
            }}
          />
        </label>
        {statusMsg && <p className="mt-2 text-xs text-emerald-300">{statusMsg}</p>}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <section aria-label="Documents list" className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
          <h2 className="text-sm font-semibold text-slate-200 mb-3">Ingested Documents ({docs.length})</h2>
          <ul className="space-y-2">
            {docs.map((d) => (
              <li key={d.id}>
                <button
                  type="button"
                  onClick={() => {
                    onSelectDoc(d.id)
                    void api.getDocument(d.id).then(setDetail)
                  }}
                  className={`w-full text-left rounded-lg border px-3 py-2.5 transition ${
                    detail?.id === d.id
                      ? 'border-indigo-500 bg-indigo-500/10'
                      : 'border-slate-800 bg-slate-950/50 hover:border-slate-700'
                  }`}
                >
                  <div className="flex items-center gap-2">
                    <FileText className="w-4 h-4 text-indigo-400 shrink-0" />
                    <span className="font-medium text-sm truncate">{d.title}</span>
                  </div>
                  <div className="mt-1 text-xs text-slate-400">
                    {d.pages} pages · {d.clauses_count} clauses · {d.tables_count} tables
                  </div>
                </button>
              </li>
            ))}
          </ul>
        </section>

        <section
          aria-label="Clause tree preview"
          className="lg:col-span-2 rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-4 max-h-[620px] overflow-y-auto"
        >
          {detail ? (
            <>
              <div className="flex items-center justify-between border-b border-slate-800 pb-3">
                <div>
                  <h2 className="text-base font-semibold">{detail.title}</h2>
                  <p className="text-xs text-slate-400">ID: {detail.id} · {detail.pages} pages</p>
                </div>
              </div>
              {detail.warnings.length > 0 && (
                <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-300 flex items-center gap-2">
                  <AlertTriangle className="w-4 h-4 shrink-0" />
                  <span>{detail.warnings.map((w) => w.message).join('; ')}</span>
                </div>
              )}
              <div className="space-y-1.5">
                {detail.clauses.map((c) => {
                  const isHighlighted = highlightClauseId === c.id
                  return (
                    <div
                      key={c.id}
                      style={{ marginLeft: `${Math.min(c.level - 1, 4) * 16}px` }}
                      className={`rounded-lg border px-3 py-2 text-sm transition ${
                        isHighlighted
                          ? 'border-amber-400 bg-amber-500/15 ring-2 ring-amber-400/40'
                          : 'border-slate-800/80 bg-slate-950/40'
                      }`}
                    >
                      <div className="flex items-center gap-2 text-xs text-slate-400">
                        <span className="font-mono font-bold text-indigo-300">{c.id}</span>
                        <span>p.{c.page}</span>
                        <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px]">{c.kind}</span>
                        {c.cross_refs.length > 0 && (
                          <span className="text-emerald-400">
                            refs: {c.cross_refs.map((x) => x.target_clause_id).join(', ')}
                          </span>
                        )}
                      </div>
                      <p className="mt-1 text-slate-200 leading-relaxed">{c.text}</p>
                    </div>
                  )
                })}
              </div>

              {detail.tables.length > 0 && (
                <div className="space-y-3 pt-2">
                  <h3 className="text-sm font-semibold flex items-center gap-2">
                    <TableIcon className="w-4 h-4 text-emerald-400" /> Extracted Tables
                  </h3>
                  {detail.tables.map((t) => (
                    <div key={t.id} className="overflow-x-auto rounded-lg border border-slate-800">
                      <div className="bg-slate-800/70 px-3 py-1.5 text-xs text-slate-300">
                        {t.id} · Page {t.page} · Linked Clause {t.clause_id ?? 'N/A'}
                      </div>
                      <table className="w-full text-xs text-left">
                        <thead className="bg-slate-900 text-slate-300">
                          <tr>
                            {t.headers.map((h, i) => (
                              <th key={i} className="px-3 py-2 border-b border-slate-800">{h}</th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {t.rows.map((row, ri) => (
                            <tr key={ri} className="border-b border-slate-800/60">
                              {row.map((cell, ci) => (
                                <td key={ci} className="px-3 py-1.5 text-slate-200">{cell}</td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  ))}
                </div>
              )}
            </>
          ) : (
            <p className="text-sm text-slate-400">Select or upload a document to inspect its clause tree.</p>
          )}
        </section>
      </div>
    </div>
  )
}
