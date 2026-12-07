import { ArrowRight, BookOpen, Code2, Play, Search, SunMoon } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { useClausio } from '../context/ClausioContext'
import { Modal } from './ui/Overlays'

export type RouteKey =
  | 'home'
  | 'ask'
  | 'whatif'
  | 'history'
  | 'account'
  | 'kb'
  | 'rules'
  | 'consistency'
  | 'eval'
  | 'upload'
  | 'users'
  | 'settings'
  | 'styleguide'

interface PaletteItem {
  id: string
  category: 'Action' | 'Rule' | 'Concept' | 'Clause'
  title: string
  subtitle: string
  onSelect: () => void
}

export function CommandPalette({
  onNavigate,
  onRunConsistency,
  onOpenRule,
  onPrefillAsk,
}: {
  onNavigate: (r: RouteKey) => void
  onRunConsistency?: () => void
  onOpenRule?: (ruleId: string) => void
  onPrefillAsk?: (q: string) => void
}) {
  const {
    commandOpen,
    setCommandOpen,
    kb,
    askableSummary,
    documents,
    isAdmin,
    toggleTheme,
    openSourceViewer,
    refreshWorkspace,
  } = useClausio()
  const [query, setQuery] = useState('')
  const [activeIdx, setActiveIdx] = useState(0)

  useEffect(() => {
    if (commandOpen) {
      setQuery('')
      setActiveIdx(0)
    }
  }, [commandOpen])

  const items = useMemo<PaletteItem[]>(() => {
    const q = query.trim()
    const baseActions: PaletteItem[] = [
      ...(q.length > 2
        ? [
            {
              id: 'act_ask_q',
              category: 'Action' as const,
              title: `Ask: "${q}"`,
              subtitle: 'Run logical inference with proof tree and citations',
              onSelect: () => {
                onPrefillAsk?.(q)
                onNavigate('ask')
              },
            },
          ]
        : []),
      ...(isAdmin
        ? [
            {
              id: 'act_consistency',
              category: 'Action' as const,
              title: 'Run consistency check',
              subtitle: 'Inspect contradictions, cycles, and overlapping numeric thresholds',
              onSelect: () => {
                onRunConsistency?.()
                onNavigate('consistency')
              },
            },
            {
              id: 'act_upload',
              category: 'Action' as const,
              title: 'Upload & ingest document',
              subtitle: 'Process DOCX, PDF, or TXT into structured clauses and rules',
              onSelect: () => onNavigate('upload'),
            },
            {
              id: 'act_users',
              category: 'Action' as const,
              title: 'Manage users & roles',
              subtitle: 'Inspect accounts, roles, and SMTP health',
              onSelect: () => onNavigate('users'),
            },
          ]
        : [
            {
              id: 'act_history',
              category: 'Action' as const,
              title: 'Open My History',
              subtitle: 'Search past answers and bookmarked proofs',
              onSelect: () => onNavigate('history'),
            },
          ]),
      {
        id: 'act_account',
        category: 'Action',
        title: 'Account & Security',
        subtitle: 'Verify email via OTP, update password, or manage theme',
        onSelect: () => onNavigate('account'),
      },
      {
        id: 'act_theme',
        category: 'Action',
        title: 'Switch color theme (Dark / Light)',
        subtitle: 'Toggle design system palette with full contrast parity',
        onSelect: () => toggleTheme(),
      },
      {
        id: 'act_refresh',
        category: 'Action',
        title: 'Refresh synced workspace',
        subtitle: 'Reload documents, live KB revision, and history',
        onSelect: () => {
          void refreshWorkspace()
        },
      },
      ...(isAdmin
        ? [
            {
              id: 'act_styleguide',
              category: 'Action' as const,
              title: 'Open /styleguide',
              subtitle: 'Inspect all design tokens and UI primitives',
              onSelect: () => onNavigate('styleguide'),
            },
          ]
        : []),
    ]

    const ql = q.toLowerCase()
    if (!isAdmin || !kb) {
      const conceptItems: PaletteItem[] = (askableSummary?.askable_concepts ?? [])
        .filter(
          (c) =>
            !ql ||
            c.id.toLowerCase().includes(ql) ||
            c.label.toLowerCase().includes(ql) ||
            c.synonyms.some((s) => s.toLowerCase().includes(ql)),
        )
        .slice(0, 6)
        .map((c) => ({
          id: `askable_${c.id}`,
          category: 'Concept' as const,
          title: c.label,
          subtitle: `predicate: ${c.id} · ask in natural language or What-If`,
          onSelect: () => {
            onPrefillAsk?.(`Explain ${c.label.toLowerCase()} rules`)
            onNavigate('ask')
          },
        }))
      const docItems: PaletteItem[] = documents
        .filter((d) => !ql || d.id.toLowerCase().includes(ql) || d.title.toLowerCase().includes(ql))
        .slice(0, 4)
        .map((d) => ({
          id: `doc_${d.id}`,
          category: 'Clause' as const,
          title: d.title || d.id,
          subtitle: `${d.clauses_count} clauses · ${d.pages} pages (inspect read-only)`,
          onSelect: () => openSourceViewer({ docId: d.id }),
        }))
      return [...baseActions, ...conceptItems, ...docItems].slice(0, 12)
    }

    const ruleItems: PaletteItem[] = kb.rules
      .filter(
        (r) =>
          !ql ||
          r.id.toLowerCase().includes(ql) ||
          r.head.predicate.toLowerCase().includes(ql) ||
          (r.source?.clause_id || '').toLowerCase().includes(ql),
      )
      .slice(0, 8)
      .map((r) => ({
        id: `rule_${r.id}`,
        category: 'Rule',
        title: `Open rule ${r.id}`,
        subtitle: `${r.head.predicate} · p${r.priority} · Cl. ${r.source?.clause_id || '?'}`,
        onSelect: () => {
          onOpenRule?.(r.id)
          onNavigate('rules')
        },
      }))

    const conceptItems: PaletteItem[] = kb.concepts
      .filter(
        (c) =>
          !ql ||
          c.id.toLowerCase().includes(ql) ||
          c.label.toLowerCase().includes(ql) ||
          c.synonyms.some((s) => s.toLowerCase().includes(ql)),
      )
      .slice(0, 6)
      .map((c) => ({
        id: `con_${c.id}`,
        category: 'Concept',
        title: c.label,
        subtitle: `predicate: ${c.predicate || c.id} (${c.value_type})`,
        onSelect: () => onNavigate('kb'),
      }))

    const clauseItems: PaletteItem[] = kb.facts
      .filter((f) => f.source?.clause_id)
      .filter(
        (f) =>
          !ql ||
          f.source.clause_id.toLowerCase().includes(ql) ||
          f.source.span_text.toLowerCase().includes(ql),
      )
      .slice(0, 5)
      .map((f) => ({
        id: `cl_${f.id}`,
        category: 'Clause',
        title: `${f.source.doc_id || 'doc'} · Clause ${f.source.clause_id}`,
        subtitle: f.source.span_text.slice(0, 72) || f.predicate,
        onSelect: () => openSourceViewer(f.source),
      }))

    if (!ql) {
      return [...baseActions, ...ruleItems.slice(0, 4), ...conceptItems.slice(0, 3)]
    }
    return [...baseActions.slice(0, 2), ...ruleItems, ...conceptItems, ...clauseItems].slice(0, 14)
  }, [
    query,
    kb,
    askableSummary,
    documents,
    isAdmin,
    onNavigate,
    onRunConsistency,
    onOpenRule,
    onPrefillAsk,
    toggleTheme,
    openSourceViewer,
    refreshWorkspace,
  ])

  const execute = (item?: PaletteItem) => {
    if (!item) return
    item.onSelect()
    setCommandOpen(false)
  }

  return (
    <Modal
      open={commandOpen}
      onOpenChange={setCommandOpen}
      title="Command Palette"
      description="Search rules, concepts, clauses, or run an action (↑↓ to select, Enter to run)."
      maxWidth="max-w-xl"
    >
      <div className="space-y-3">
        <div className="flex items-center gap-2 rounded-[10px] border border-[var(--border-strong)] bg-[var(--surface-2)] px-3">
          <Search className="h-4 w-4 text-[var(--text-3)]" />
          <input
            autoFocus
            value={query}
            onChange={(e) => {
              setQuery(e.target.value)
              setActiveIdx(0)
            }}
            onKeyDown={(e) => {
              if (e.key === 'ArrowDown') {
                e.preventDefault()
                setActiveIdx((i) => Math.min(items.length - 1, i + 1))
              } else if (e.key === 'ArrowUp') {
                e.preventDefault()
                setActiveIdx((i) => Math.max(0, i - 1))
              } else if (e.key === 'Enter') {
                e.preventDefault()
                execute(items[activeIdx])
              }
            }}
            placeholder="Ask a question, search rules (e.g. R12), or jump to a view..."
            className="h-10 w-full bg-transparent text-[13px] text-[var(--text-1)] placeholder:text-[var(--text-3)] focus:outline-none"
          />
          <kbd className="rounded bg-[var(--surface-3)] px-1.5 py-0.5 font-mono text-[10px] text-[var(--text-3)]">
            ESC
          </kbd>
        </div>

        <ul role="listbox" className="max-h-72 space-y-1 overflow-y-auto">
          {items.map((item, idx) => {
            const active = idx === activeIdx
            return (
              <li key={item.id}>
                <button
                  type="button"
                  onMouseEnter={() => setActiveIdx(idx)}
                  onClick={() => execute(item)}
                  className={`flex w-full items-center justify-between gap-3 rounded-[10px] px-3 py-2 text-left transition-colors cursor-pointer ${
                    active ? 'bg-[var(--accent-soft)] text-[var(--text-1)]' : 'hover:bg-[var(--surface-2)]'
                  }`}
                >
                  <div className="flex min-w-0 items-center gap-2.5">
                    {item.category === 'Rule' ? (
                      <Code2 className="h-4 w-4 shrink-0 text-[var(--accent)]" />
                    ) : item.category === 'Action' && item.id === 'act_theme' ? (
                      <SunMoon className="h-4 w-4 shrink-0 text-[var(--warning)]" />
                    ) : item.category === 'Clause' ? (
                      <BookOpen className="h-4 w-4 shrink-0 text-[var(--info)]" />
                    ) : (
                      <Play className="h-4 w-4 shrink-0 text-[var(--text-3)]" />
                    )}
                    <div className="min-w-0">
                      <div className="truncate text-[13px] font-medium text-[var(--text-1)]">
                        {item.title}
                      </div>
                      <div className="truncate text-[11px] text-[var(--text-3)]">{item.subtitle}</div>
                    </div>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <span className="rounded bg-[var(--surface-3)] px-1.5 py-0.5 font-mono text-[10px] text-[var(--text-2)]">
                      {item.category}
                    </span>
                    <ArrowRight className="h-3.5 w-3.5 text-[var(--text-3)]" />
                  </div>
                </button>
              </li>
            )
          })}
        </ul>
      </div>
    </Modal>
  )
}
