import { BookOpen, History, Search, Star } from 'lucide-react'
import { useMemo, useState } from 'react'
import { api } from '../api/client'
import type { RouteKey } from '../components/CommandPalette'
import { StaggerGroup, StaggerItem } from '../components/ui/Motion3D'
import { EmptyState } from '../components/ui/Overlays'
import { Badge, Button, Card, Input } from '../components/ui/Primitives'
import { useClausio } from '../context/ClausioContext'

export function UserHistoryPage({
  onAskQuestion,
  onNavigate,
}: {
  onAskQuestion: (q: string) => void
  onNavigate: (r: RouteKey) => void
}) {
  const { history, refreshWorkspace, openSourceViewer, pushToast } = useClausio()
  const [search, setSearch] = useState('')
  const [onlyBookmarked, setOnlyBookmarked] = useState(false)

  const filtered = useMemo(() => {
    const ql = search.trim().toLowerCase()
    return history.filter((item) => {
      if (onlyBookmarked && !item.bookmarked) return false
      if (!ql) return true
      return (
        item.question.toLowerCase().includes(ql) ||
        item.answer_card.one_line_answer.toLowerCase().includes(ql) ||
        item.verdict.toLowerCase().includes(ql)
      )
    })
  }, [history, search, onlyBookmarked])

  const handleToggleStar = async (turnId: string) => {
    try {
      await api.toggleHistoryBookmark(turnId)
      await refreshWorkspace(true)
    } catch (err) {
      pushToast({
        title: 'Bookmark failed',
        description: err instanceof Error ? err.message : 'Error',
        variant: 'danger',
      })
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold tracking-[-0.02em] text-[var(--text-1)]">
            My Question History &amp; Saved Proofs
          </h1>
          <p className="text-[12px] text-[var(--text-3)]">
            Private, account-scoped query archive with verified verdicts, citations, and bookmarks.
          </p>
        </div>
        <Button variant="primary" size="sm" onClick={() => onNavigate('ask')}>
          Ask New Question
        </Button>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <div className="relative flex-1 min-w-[240px]">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[var(--text-3)]" />
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter your questions, answers, or verdicts..."
            className="pl-9"
          />
        </div>
        <Button
          variant={onlyBookmarked ? 'primary' : 'secondary'}
          size="md"
          onClick={() => setOnlyBookmarked((v) => !v)}
        >
          <Star className={`h-3.5 w-3.5 ${onlyBookmarked ? 'fill-current' : ''}`} />
          Bookmarked Only
        </Button>
      </div>

      {filtered.length === 0 ? (
        <EmptyState
          icon={<History className="h-5 w-5" />}
          title={onlyBookmarked ? 'No bookmarked proofs yet' : 'No question history yet'}
          description="Ask a question in the Ask workspace and your verified answers and proof citations will be stored here."
          action={
            <Button variant="primary" size="sm" onClick={() => onNavigate('ask')}>
              Go to Ask &amp; Verify
            </Button>
          }
        />
      ) : (
        <StaggerGroup className="space-y-3">
          {filtered.map((item) => (
            <StaggerItem key={item.id}>
              <Card className="space-y-3">
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge
                      tone={
                        item.verdict === 'yes'
                          ? 'success'
                          : item.verdict === 'no'
                            ? 'danger'
                            : item.verdict === 'conflict'
                              ? 'warning'
                              : item.verdict === 'abstain'
                                ? 'neutral'
                                : 'accent'
                      }
                    >
                      {item.verdict}
                    </Badge>
                    <Badge tone="neutral" mono>
                      {(item.confidence * 100).toFixed(0)}% conf
                    </Badge>
                    <span className="font-mono text-[11px] text-[var(--text-3)]">
                      {new Date(item.created_at * 1000).toLocaleString()}
                    </span>
                  </div>
                  <h2 className="text-[14px] font-semibold text-[var(--text-1)]">
                    {item.question}
                  </h2>
                  <p className="text-[13px] text-[var(--text-2)]">
                    {item.answer_card.one_line_answer}
                  </p>
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  <button
                    type="button"
                    aria-label={item.bookmarked ? 'Remove bookmark' : 'Bookmark proof'}
                    onClick={() => void handleToggleStar(item.id)}
                    className={`flex h-8 w-8 items-center justify-center rounded-[8px] border transition-colors cursor-pointer ${
                      item.bookmarked
                        ? 'border-[var(--warning)]/40 bg-[var(--warning-soft)] text-[var(--warning)]'
                        : 'border-[var(--border)] bg-[var(--surface-2)] text-[var(--text-3)] hover:text-[var(--text-1)]'
                    }`}
                  >
                    <Star className={`h-3.5 w-3.5 ${item.bookmarked ? 'fill-current' : ''}`} />
                  </button>
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => onAskQuestion(item.question)}
                  >
                    Re-run
                  </Button>
                </div>
              </div>

              {item.answer_card.citations.length > 0 && (
                <div className="flex flex-wrap gap-1.5 border-t border-[var(--border)] pt-2.5">
                  {item.answer_card.citations.slice(0, 5).map((c, idx) => (
                    <button
                      key={`${item.id}_c_${idx}`}
                      type="button"
                      onClick={() => openSourceViewer(c)}
                      className="btn-3d-secondary inline-flex items-center gap-1 rounded-[8px] border border-[var(--border)] bg-[var(--surface-2)] px-2 py-1 font-mono text-[11px] text-[var(--text-2)] transition-all duration-150 hover:-translate-y-0.5 hover:border-[var(--accent)] hover:text-[var(--accent)] hover:shadow-[0_6px_14px_rgba(94,234,212,0.16)] cursor-pointer"
                    >
                      <BookOpen className="h-3 w-3" />
                      {api.formatCitationLabel(c)}
                    </button>
                  ))}
                </div>
              )}
              </Card>
            </StaggerItem>
          ))}
        </StaggerGroup>
      )}
    </div>
  )
}
