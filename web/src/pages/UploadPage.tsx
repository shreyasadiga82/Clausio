import { FileText, Trash2, UploadCloud } from 'lucide-react'
import { useState, type DragEvent } from 'react'
import { api } from '../api/client'
import type { RouteKey } from '../components/CommandPalette'
import { Stepper, type StepItem } from '../components/ui/DataDisplay'
import { ConfirmDialog } from '../components/ui/Overlays'
import { Badge, Button, Card } from '../components/ui/Primitives'
import { useClausio } from '../context/ClausioContext'
import type { DocumentDetail, ExtractionReport } from '../types/clausio'

export function UploadPage({ onNavigate }: { onNavigate: (r: RouteKey) => void }) {
  const { documents, extractionReports, refreshWorkspace, pushToast, openSourceViewer } = useClausio()
  const [dragging, setDragging] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [deleteDocId, setDeleteDocId] = useState<string | null>(null)
  const [lastUpload, setLastUpload] = useState<{
    document: DocumentDetail
    extraction: ExtractionReport
    kb_version: number
  } | null>(null)
  const [steps, setSteps] = useState<StepItem[]>([
    { label: 'Reading', status: 'pending' },
    { label: 'Structuring', status: 'pending' },
    { label: 'Extracting', status: 'pending' },
    { label: 'Building KB', status: 'pending' },
  ])

  const processFile = async (file: File) => {
    setUploading(true)
    setSteps([
      { label: 'Reading', status: 'active' },
      { label: 'Structuring', status: 'pending' },
      { label: 'Extracting', status: 'pending' },
      { label: 'Building KB', status: 'pending' },
    ])
    try {
      const res = await api.uploadDocument(file)
      setSteps([
        { label: 'Reading', status: 'done', detail: `${res.document.pages} pages` },
        { label: 'Structuring', status: 'done', detail: `${res.document.clauses.length} clauses` },
        { label: 'Extracting', status: 'done', detail: `${res.extraction.rules_count} rules` },
        { label: 'Building KB', status: 'done', detail: `KB v${res.kb_version}` },
      ])
      setLastUpload(res)
      await refreshWorkspace()
      pushToast({ title: `Ingested ${res.document.id}`, variant: 'success' })
    } catch (e) {
      setSteps((prev) => prev.map((s) => (s.status === 'active' ? { ...s, status: 'error' } : s)))
      pushToast({
        title: 'Upload failed',
        description: e instanceof Error ? e.message : 'Error',
        variant: 'danger',
      })
    } finally {
      setUploading(false)
    }
  }

  const onDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault()
    setDragging(false)
    const f = e.dataTransfer.files?.[0]
    if (f) void processFile(f)
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold tracking-[-0.02em] text-[var(--text-1)]">
            Document Upload &amp; Ingestion
          </h1>
          <p className="text-[12px] text-[var(--text-3)]">
            Ingests DOCX, PDF, TXT, or Markdown through hierarchical structure parsing and declarative extraction, syncing instantly to all connected users.
          </p>
        </div>
      </div>

      {/* Drag & drop card */}
      <Card
        onDragOver={(e) => {
          e.preventDefault()
          setDragging(true)
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={`flex flex-col items-center justify-center border-dashed py-12 text-center transition-colors ${
          dragging ? 'border-[var(--accent)] bg-[var(--accent-soft)]' : ''
        }`}
      >
        <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-[14px] border border-[var(--border)] bg-[var(--surface-2)] text-[var(--accent)]">
          <UploadCloud className="h-6 w-6" />
        </div>
        <div className="text-[15px] font-semibold text-[var(--text-1)]">
          Drop DOCX, PDF, or TXT document here
        </div>
        <p className="mt-1 text-[12px] text-[var(--text-2)]">
          Preserves clause numbers, page provenance, and structured tables automatically.
        </p>
        <label className="mt-4 inline-flex cursor-pointer items-center gap-2 rounded-[12px] bg-[var(--accent)] px-4 py-2 text-[13px] font-medium text-[var(--accent-ink)] hover:brightness-105">
          <input
            type="file"
            accept=".docx,.pdf,.txt,.md"
            className="hidden"
            disabled={uploading}
            onChange={(e) => {
              const f = e.target.files?.[0]
              e.target.value = ''
              if (f) void processFile(f)
            }}
          />
          {uploading ? 'Processing…' : 'Choose File'}
        </label>
      </Card>

      <Card className="space-y-4">
        <div className="text-[13px] font-semibold text-[var(--text-1)]">Pipeline Progress</div>
        <Stepper steps={steps} />
        {lastUpload && (
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--border)] pt-3 text-[12px]">
            <div className="flex flex-wrap gap-2">
              <Badge tone="accent" mono>{lastUpload.document.clauses.length} clauses</Badge>
              <Badge tone="success" mono>{lastUpload.extraction.rules_count} rules</Badge>
              <Badge tone="info" mono>{lastUpload.extraction.facts_count} facts</Badge>
              <Badge tone="neutral" mono>
                {lastUpload.extraction.coverage.clause_coverage_pct.toFixed(1)}% coverage
              </Badge>
            </div>
            <Button size="sm" variant="secondary" onClick={() => onNavigate('kb')}>
              Explore Extracted KB →
            </Button>
          </div>
        )}
      </Card>

      {/* Active Workspace Documents */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        {documents.map((doc) => {
          const rep = extractionReports[doc.id]
          return (
            <Card key={doc.id} className="space-y-3">
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-center gap-2">
                  <FileText className="h-4 w-4 text-[var(--accent)]" />
                  <h2 className="text-[14px] font-semibold text-[var(--text-1)]">{doc.title || doc.id}</h2>
                </div>
                <Badge tone="neutral" mono>{doc.pages}p</Badge>
              </div>
              <div className="flex flex-wrap gap-2 text-[11px]">
                <Badge tone="info" mono>{doc.clauses_count} clauses</Badge>
                <Badge tone="neutral" mono>{doc.tables_count} tables</Badge>
                {rep && (
                  <Badge tone="success" mono>{rep.coverage.clause_coverage_pct.toFixed(1)}% cov</Badge>
                )}
              </div>
              <div className="flex gap-2">
                <Button
                  size="sm"
                  variant="secondary"
                  className="flex-1"
                  onClick={() => openSourceViewer({ docId: doc.id, page: 1 })}
                >
                  Inspect Clauses
                </Button>
                <Button
                  size="sm"
                  variant="danger"
                  aria-label={`Delete ${doc.id}`}
                  onClick={() => setDeleteDocId(doc.id)}
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </Button>
              </div>
            </Card>
          )
        })}
      </div>

      <ConfirmDialog
        open={Boolean(deleteDocId)}
        onOpenChange={(v) => {
          if (!v) setDeleteDocId(null)
        }}
        title={`Delete document "${deleteDocId ?? ''}"?`}
        message="Removes the document along with every extracted fact, rule, and review item originating from it across all active users."
        confirmLabel="Delete Document"
        onConfirm={async () => {
          if (!deleteDocId) return
          await api.deleteDocument(deleteDocId)
          await refreshWorkspace()
          pushToast({ title: `Deleted ${deleteDocId}`, variant: 'info' })
        }}
      />
    </div>
  )
}
