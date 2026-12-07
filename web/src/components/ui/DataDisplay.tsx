import { motion, useReducedMotion } from 'framer-motion'
import { ArrowDown, ArrowUp, Check, Copy } from 'lucide-react'
import { useMemo, useRef, useState, type ReactNode } from 'react'

export interface ColumnDef<T> {
  key: string
  header: string
  width?: string
  sortValue?: (row: T) => string | number
  render: (row: T) => ReactNode
}

export function DataTable<T>({
  rows,
  columns,
  rowKey,
  height = 360,
  rowHeight = 42,
  onRowClick,
  emptyLabel = 'No rows match the current filter.',
}: {
  rows: T[]
  columns: ColumnDef<T>[]
  rowKey: (row: T, idx: number) => string
  height?: number
  rowHeight?: number
  onRowClick?: (row: T) => void
  emptyLabel?: string
}) {
  const [sortCol, setSortCol] = useState<string | null>(null)
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('asc')
  const [scrollTop, setScrollTop] = useState(0)
  const scrollRef = useRef<HTMLDivElement | null>(null)

  const sorted = useMemo(() => {
    if (!sortCol) return rows
    const col = columns.find((c) => c.key === sortCol)
    if (!col?.sortValue) return rows
    const getVal = col.sortValue
    return [...rows].sort((a, b) => {
      const av = getVal(a)
      const bv = getVal(b)
      if (av === bv) return 0
      const cmp = av < bv ? -1 : 1
      return sortDir === 'asc' ? cmp : -cmp
    })
  }, [rows, columns, sortCol, sortDir])

  // Window virtualization for smooth 10k-row tables
  const overscan = 6
  const visibleCount = Math.ceil(height / rowHeight) + overscan * 2
  const startIdx = Math.max(0, Math.floor(scrollTop / rowHeight) - overscan)
  const endIdx = Math.min(sorted.length, startIdx + visibleCount)
  const topSpacer = startIdx * rowHeight
  const bottomSpacer = Math.max(0, (sorted.length - endIdx) * rowHeight)
  const visibleRows = sorted.slice(startIdx, endIdx)

  const toggleSort = (col: ColumnDef<T>) => {
    if (!col.sortValue) return
    if (sortCol === col.key) {
      setSortDir((d) => (d === 'asc' ? 'desc' : 'asc'))
    } else {
      setSortCol(col.key)
      setSortDir('asc')
    }
  }

  return (
    <div className="overflow-hidden rounded-[12px] border border-[var(--border)] bg-[var(--surface-1)]">
      <div
        ref={scrollRef}
        onScroll={(e) => setScrollTop(e.currentTarget.scrollTop)}
        style={{ maxHeight: height }}
        className="overflow-auto"
      >
        <table className="w-full border-collapse text-left text-[13px]">
          <thead className="sticky top-0 z-10 border-b border-[var(--border)] bg-[var(--surface-2)] text-[12px] font-medium text-[var(--text-2)]">
            <tr>
              {columns.map((c) => (
                <th
                  key={c.key}
                  style={{ width: c.width }}
                  className={`px-3 py-2.5 ${c.sortValue ? 'cursor-pointer select-none hover:text-[var(--text-1)]' : ''}`}
                  onClick={() => toggleSort(c)}
                >
                  <span className="inline-flex items-center gap-1">
                    {c.header}
                    {sortCol === c.key &&
                      (sortDir === 'asc' ? (
                        <ArrowUp className="h-3 w-3 text-[var(--accent)]" />
                      ) : (
                        <ArrowDown className="h-3 w-3 text-[var(--accent)]" />
                      ))}
                  </span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {sorted.length === 0 ? (
              <tr>
                <td colSpan={columns.length} className="px-4 py-8 text-center text-[var(--text-3)]">
                  {emptyLabel}
                </td>
              </tr>
            ) : (
              <>
                {topSpacer > 0 && (
                  <tr style={{ height: topSpacer }}>
                    <td colSpan={columns.length} />
                  </tr>
                )}
                {visibleRows.map((row, idx) => (
                  <tr
                    key={rowKey(row, startIdx + idx)}
                    onClick={onRowClick ? () => onRowClick(row) : undefined}
                    style={{ height: rowHeight }}
                    className={`border-b border-[var(--border)]/60 transition-colors ${
                      onRowClick ? 'cursor-pointer hover:bg-[var(--surface-2)]' : ''
                    }`}
                  >
                    {columns.map((c) => (
                      <td key={c.key} className="px-3 py-2 align-middle text-[var(--text-1)]">
                        {c.render(row)}
                      </td>
                    ))}
                  </tr>
                ))}
                {bottomSpacer > 0 && (
                  <tr style={{ height: bottomSpacer }}>
                    <td colSpan={columns.length} />
                  </tr>
                )}
              </>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}

export function CodeBlock({
  code,
  language = 'clausio-dsl',
  maxHeight = '280px',
}: {
  code: string
  language?: string
  maxHeight?: string
}) {
  const [copied, setCopied] = useState(false)
  const copy = () => {
    void navigator.clipboard.writeText(code)
    setCopied(true)
    window.setTimeout(() => setCopied(false), 1500)
  }
  return (
    <div className="overflow-hidden rounded-[12px] border border-[var(--border)] bg-[var(--surface-2)]">
      <div className="flex items-center justify-between border-b border-[var(--border)] px-3 py-1.5 text-[11px] text-[var(--text-3)]">
        <span className="font-mono uppercase">{language}</span>
        <button
          type="button"
          onClick={copy}
          className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[var(--text-2)] hover:text-[var(--text-1)] cursor-pointer"
        >
          {copied ? <Check className="h-3 w-3 text-[var(--success)]" /> : <Copy className="h-3 w-3" />}
          {copied ? 'Copied' : 'Copy'}
        </button>
      </div>
      <pre
        style={{ maxHeight }}
        className="overflow-auto p-3 font-mono text-[12px] leading-relaxed text-[var(--text-1)]"
      >
        <code>{code}</code>
      </pre>
    </div>
  )
}

export interface StepItem {
  label: string
  status: 'pending' | 'active' | 'done' | 'error'
  detail?: string
}

export function Stepper({ steps }: { steps: StepItem[] }) {
  const reduced = useReducedMotion()
  return (
    <ol className="flex flex-wrap items-center gap-3">
      {steps.map((s, idx) => {
        const tone =
          s.status === 'done'
            ? 'border-[var(--success)]/45 bg-[var(--success-soft)] text-[var(--success)] shadow-[0_0_14px_rgba(52,211,153,0.16)]'
            : s.status === 'active'
              ? 'border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)] shadow-[0_0_18px_rgba(94,234,212,0.28)]'
              : s.status === 'error'
                ? 'border-[var(--danger)]/40 bg-[var(--danger-soft)] text-[var(--danger)]'
                : 'border-[var(--border)] bg-[var(--surface-2)] text-[var(--text-3)]'
        return (
          <li key={s.label} className="flex items-center gap-2">
            <motion.span
              key={`${s.label}-${s.status}`}
              initial={reduced ? false : { scale: 0.78, opacity: 0.7 }}
              animate={{ scale: 1, opacity: 1 }}
              transition={{ type: 'spring', stiffness: 420, damping: 24 }}
              className={`inline-flex h-6 w-6 items-center justify-center rounded-full border font-mono text-[11px] font-semibold shadow-[inset_0_1px_0_rgba(255,255,255,0.08)] ${tone}`}
            >
              {s.status === 'done' ? <Check className="h-3 w-3" /> : idx + 1}
            </motion.span>
            <div>
              <div className="text-[12px] font-medium text-[var(--text-1)]">{s.label}</div>
              {s.detail && <div className="text-[11px] text-[var(--text-3)]">{s.detail}</div>}
            </div>
            {idx < steps.length - 1 && (
              <span
                className="relative mx-1 h-[2px] w-6 overflow-hidden rounded-full bg-[var(--border-strong)]"
                aria-hidden="true"
              >
                <motion.span
                  initial={false}
                  animate={{
                    scaleX: s.status === 'done' ? 1 : s.status === 'active' ? 0.5 : 0,
                  }}
                  transition={{ duration: 0.25, ease: [0.22, 1, 0.36, 1] }}
                  style={{ originX: 0 }}
                  className="absolute inset-0 rounded-full bg-[var(--accent)]"
                />
              </span>
            )}
          </li>
        )
      })}
    </ol>
  )
}

export function ThresholdBar({
  domainMin = 0,
  domainMax = 100,
  feasibleMin,
  feasibleMax,
  unit = '',
  label,
}: {
  domainMin?: number
  domainMax?: number
  feasibleMin?: number | null
  feasibleMax?: number | null
  unit?: string
  label?: string
}) {
  const span = Math.max(1e-6, domainMax - domainMin)
  const low = feasibleMin ?? domainMin
  const high = feasibleMax ?? domainMax
  const leftPct = Math.max(0, Math.min(100, ((low - domainMin) / span) * 100))
  const rightPct = Math.max(leftPct, Math.min(100, ((high - domainMin) / span) * 100))
  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between text-[12px]">
        <span className="text-[var(--text-2)]">{label || 'Feasible interval'}</span>
        <span className="font-mono tabular-nums text-[var(--accent)]">
          [{feasibleMin ?? domainMin}
          {unit}, {feasibleMax ?? domainMax}
          {unit}]
        </span>
      </div>
      <div className="relative h-2.5 w-full overflow-hidden rounded-full bg-[var(--surface-3)]">
        <div
          className="absolute top-0 bottom-0 rounded-full bg-[var(--accent)] transition-all duration-200"
          style={{ left: `${leftPct}%`, width: `${Math.max(2, rightPct - leftPct)}%` }}
        />
      </div>
      <div className="flex justify-between font-mono text-[11px] tabular-nums text-[var(--text-3)]">
        <span>
          {domainMin}
          {unit}
        </span>
        <span>
          {domainMax}
          {unit}
        </span>
      </div>
    </div>
  )
}

export function DiffView({
  added = [],
  removed = [],
  modified = [],
}: {
  added?: string[]
  removed?: string[]
  modified?: { id: string; before?: string; after?: string }[]
}) {
  if (added.length === 0 && removed.length === 0 && modified.length === 0) {
    return (
      <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface-2)] p-4 text-[12px] text-[var(--text-3)]">
        No rule or fact differences recorded yet.
      </div>
    )
  }
  return (
    <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
      <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface-2)] p-3">
        <div className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-[var(--success)]">
          Added ({added.length})
        </div>
        {added.length === 0 ? (
          <p className="text-[12px] text-[var(--text-3)]">None</p>
        ) : (
          <ul className="space-y-1 font-mono text-[12px] text-[var(--success)]">
            {added.map((id) => (
              <li key={id}>+ {id}</li>
            ))}
          </ul>
        )}
      </div>
      <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface-2)] p-3">
        <div className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-[var(--danger)]">
          Removed ({removed.length}) / Modified ({modified.length})
        </div>
        <ul className="space-y-1 font-mono text-[12px]">
          {removed.map((id) => (
            <li key={id} className="text-[var(--danger)]">
              - {id}
            </li>
          ))}
          {modified.map((m) => (
            <li key={m.id} className="text-[var(--warning)]">
              ~ {m.id}
            </li>
          ))}
          {removed.length === 0 && modified.length === 0 && (
            <li className="text-[var(--text-3)]">None</li>
          )}
        </ul>
      </div>
    </div>
  )
}
