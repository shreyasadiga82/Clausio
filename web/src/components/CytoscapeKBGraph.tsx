import cytoscape, { type Core, type ElementDefinition } from 'cytoscape'
import { Focus, Maximize2, ZoomIn, ZoomOut } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useClausio } from '../context/ClausioContext'
import type { KBView } from '../types/clausio'

export type GraphLayoutMode = 'cose' | 'breadthfirst' | 'concentric'

interface SelectedGraphNode {
  id: string
  kind: 'concept' | 'rule' | 'exception' | 'fact'
  label: string
}

export function CytoscapeKBGraph({
  kb,
  height = '460px',
  compact = false,
  searchQuery = '',
  filterDocId = 'all',
  conflictPairs = [],
  onSelectNode,
}: {
  kb: KBView
  height?: string
  compact?: boolean
  searchQuery?: string
  filterDocId?: string
  conflictPairs?: [string, string][]
  onSelectNode?: (node: SelectedGraphNode) => void
}) {
  const { theme } = useClausio()
  const containerRef = useRef<HTMLDivElement | null>(null)
  const cyRef = useRef<Core | null>(null)
  const [layout, setLayout] = useState<GraphLayoutMode>('cose')
  const [focusedId, setFocusedId] = useState<string | null>(null)

  const { elements, shownCount, totalCount } = useMemo(() => {
    const out: ElementDefinition[] = []
    const added = new Set<string>()
    const pushNode = (id: string, label: string, kind: 'concept' | 'rule' | 'exception' | 'fact') => {
      if (added.has(id)) return
      added.add(id)
      out.push({ data: { id, label, kind } })
    }

    // Filter rules and facts cleanly by doc if chosen
    const rules = kb.rules.filter(
      (r) => filterDocId === 'all' || r.source?.doc_id === filterDocId || r.origin === 'curated',
    )
    const facts = kb.facts.filter(
      (f) => filterDocId === 'all' || f.source?.doc_id === filterDocId,
    )

    // Cluster cap above 500 elements to maintain smooth 60fps
    const maxRules = compact ? 18 : 140
    const maxFacts = compact ? 10 : 80
    const qLower = searchQuery.trim().toLowerCase()

    const matchingRules = qLower
      ? rules.filter(
          (r) =>
            r.id.toLowerCase().includes(qLower) ||
            r.head.predicate.toLowerCase().includes(qLower),
        )
      : rules

    for (const r of matchingRules.slice(0, maxRules)) {
      const headPred = r.head.predicate
      pushNode(headPred, headPred, 'concept')
      const rKind = r.exception_of ? 'exception' : 'rule'
      pushNode(r.id, r.id, rKind)
      out.push({
        data: {
          id: `e_${r.id}_h`,
          source: r.id,
          target: headPred,
          kind: r.exception_of ? 'exception' : 'concludes',
          edgeLabel: r.exception_of ? 'overrides' : 'concludes',
        },
      })
      for (const lit of r.body) {
        const atom = lit.atom as { predicate?: string } | undefined
        if (atom?.predicate) {
          pushNode(atom.predicate, atom.predicate, 'concept')
          out.push({
            data: {
              id: `e_${atom.predicate}_${r.id}`,
              source: atom.predicate,
              target: r.id,
              kind: 'premise',
              edgeLabel: 'premise',
            },
          })
        }
      }
      if (r.exception_of && added.has(r.exception_of)) {
        out.push({
          data: {
            id: `e_exc_${r.id}_${r.exception_of}`,
            source: r.id,
            target: r.exception_of,
            kind: 'exception',
            edgeLabel: 'defeats',
          },
        })
      }
    }

    for (const f of facts.slice(0, maxFacts)) {
      if (qLower && !f.predicate.toLowerCase().includes(qLower) && !f.id.toLowerCase().includes(qLower)) {
        continue
      }
      pushNode(f.predicate, f.predicate, 'concept')
      pushNode(f.id, f.id, 'fact')
      out.push({
        data: {
          id: `e_f_${f.id}`,
          source: f.id,
          target: f.predicate,
          kind: 'fact',
          edgeLabel: 'grounds',
        },
      })
    }

    for (const [a, b] of conflictPairs) {
      if (added.has(a) && added.has(b)) {
        out.push({
          data: {
            id: `e_conf_${a}_${b}`,
            source: a,
            target: b,
            kind: 'contradiction',
            edgeLabel: 'conflict',
          },
        })
      }
    }

    return {
      elements: out,
      shownCount: added.size,
      totalCount: kb.rules.length + kb.facts.length + kb.concepts.length,
    }
  }, [kb, compact, searchQuery, filterDocId, conflictPairs])

  useEffect(() => {
    if (!containerRef.current) return
    const isDark = theme === 'dark'
    const textCol = isDark ? '#E4E4E7' : '#0E0E11'
    const edgeBase = isDark ? 'rgba(255,255,255,0.22)' : 'rgba(14,14,17,0.25)'
    const accent = isDark ? '#5EEAD4' : '#0D9488'
    const info = isDark ? '#7DD3FC' : '#0369A1'
    const warn = isDark ? '#FBBF24' : '#B45309'
    const danger = isDark ? '#F87171' : '#B91C1C'
    const conceptBg = isDark ? '#27272A' : '#E4E4E7'
    const outlineCol = isDark ? '#111114' : '#FFFFFF'

    const cy = cytoscape({
      container: containerRef.current,
      elements,
      style: [
        {
          selector: 'node[kind="concept"]',
          style: {
            shape: 'ellipse',
            'background-color': conceptBg,
            'border-color': textCol,
            'border-width': 1,
            label: 'data(label)',
            color: textCol,
            'font-size': compact ? 9 : 11,
            'font-family': 'Inter, sans-serif',
            'text-valign': 'bottom',
            'text-margin-y': 5,
            width: compact ? 18 : 24,
            height: compact ? 18 : 24,
          },
        },
        {
          selector: 'node[kind="fact"]',
          style: {
            shape: 'round-rectangle',
            'background-color': info,
            'border-color': outlineCol,
            'border-width': 1.5,
            label: compact ? '' : 'data(label)',
            color: textCol,
            'font-size': 9,
            'font-family': 'JetBrains Mono, monospace',
            'text-valign': 'bottom',
            'text-margin-y': 4,
            width: compact ? 14 : 18,
            height: compact ? 14 : 18,
          },
        },
        {
          selector: 'node[kind="rule"]',
          style: {
            shape: 'hexagon',
            'background-color': accent,
            'border-color': outlineCol,
            'border-width': 1.5,
            label: compact ? '' : 'data(label)',
            color: textCol,
            'font-size': 9,
            'font-family': 'JetBrains Mono, monospace',
            'text-valign': 'bottom',
            'text-margin-y': 4,
            width: compact ? 16 : 22,
            height: compact ? 16 : 22,
          },
        },
        {
          selector: 'node[kind="exception"]',
          style: {
            shape: 'diamond',
            'background-color': warn,
            'border-color': outlineCol,
            'border-width': 1.5,
            label: compact ? '' : 'data(label)',
            color: textCol,
            'font-size': 9,
            'font-family': 'JetBrains Mono, monospace',
            'text-valign': 'bottom',
            'text-margin-y': 4,
            width: compact ? 18 : 24,
            height: compact ? 18 : 24,
          },
        },
        {
          selector: 'edge',
          style: {
            width: 1.3,
            'line-color': edgeBase,
            'target-arrow-color': edgeBase,
            'target-arrow-shape': 'triangle',
            'curve-style': 'bezier',
            'arrow-scale': 0.75,
          },
        },
        {
          selector: 'edge[kind="exception"]',
          style: {
            'line-color': warn,
            'target-arrow-color': warn,
            'line-style': 'dashed',
            width: 1.8,
          },
        },
        {
          selector: 'edge[kind="contradiction"]',
          style: {
            'line-color': danger,
            'target-arrow-color': danger,
            'line-style': 'dashed',
            width: 2.2,
          },
        },
        {
          selector: 'node:selected',
          style: {
            'border-width': 3,
            'border-color': accent,
          },
        },
        {
          selector: '.dimmed',
          style: { opacity: 0.16 },
        },
      ],
      layout: {
        name: layout,
        animate: false,
        padding: compact ? 16 : 28,
      },
    })

    cy.on('tap', 'node', (evt) => {
      const node = evt.target
      const id = String(node.data('id'))
      const kind = node.data('kind') as SelectedGraphNode['kind']
      const label = String(node.data('label'))
      setFocusedId(id)
      onSelectNode?.({ id, kind, label })
      const hood = node.closedNeighborhood()
      cy.elements().addClass('dimmed')
      hood.removeClass('dimmed')
    })

    cy.on('tap', (evt) => {
      if (evt.target === cy) {
        setFocusedId(null)
        cy.elements().removeClass('dimmed')
      }
    })

    cyRef.current = cy
    return () => cy.destroy()
  }, [elements, layout, theme, compact, onSelectNode])

  return (
    <div className="relative overflow-hidden rounded-[14px] border border-[var(--border)] bg-[var(--surface-2)]">
      {!compact && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--surface-1)]/80 px-3 py-2 text-[12px]">
          <div className="flex flex-wrap items-center gap-3 text-[var(--text-2)]">
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-full border border-[var(--text-2)] bg-[var(--surface-3)]" />
              Concept
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-[3px] bg-[var(--info)]" /> Fact
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rotate-45 bg-[var(--accent)]" /> Rule
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rotate-45 border border-[var(--warning)] bg-[var(--warning)]" /> Exception
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-4 border-t-2 border-dashed border-[var(--danger)]" /> Conflict
            </span>
          </div>

          <div className="flex items-center gap-1.5">
            {(['cose', 'breadthfirst', 'concentric'] as GraphLayoutMode[]).map((m) => (
              <button
                key={m}
                type="button"
                onClick={() => setLayout(m)}
                className={`rounded-[8px] px-2 py-1 text-[11px] font-medium cursor-pointer ${
                  layout === m
                    ? 'bg-[var(--accent-soft)] text-[var(--accent)]'
                    : 'text-[var(--text-2)] hover:text-[var(--text-1)]'
                }`}
              >
                {m === 'cose' ? 'Force' : m === 'breadthfirst' ? 'Hierarchy' : 'Radial'}
              </button>
            ))}
            <button
              type="button"
              aria-label="Zoom in"
              onClick={() => cyRef.current?.zoom((cyRef.current?.zoom() || 1) * 1.2)}
              className="rounded p-1 text-[var(--text-2)] hover:text-[var(--text-1)] cursor-pointer"
            >
              <ZoomIn className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              aria-label="Zoom out"
              onClick={() => cyRef.current?.zoom((cyRef.current?.zoom() || 1) * 0.85)}
              className="rounded p-1 text-[var(--text-2)] hover:text-[var(--text-1)] cursor-pointer"
            >
              <ZoomOut className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              aria-label="Reset zoom and focus"
              onClick={() => {
                setFocusedId(null)
                cyRef.current?.elements().removeClass('dimmed')
                cyRef.current?.fit(undefined, 24)
              }}
              className="rounded p-1 text-[var(--text-2)] hover:text-[var(--text-1)] cursor-pointer"
            >
              <Maximize2 className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      )}

      <div ref={containerRef} style={{ height }} className="w-full" aria-label="Knowledge graph canvas" />

      {!compact && (
        <div className="pointer-events-none absolute bottom-3 left-3 flex items-center gap-2 rounded-[8px] border border-[var(--border)] bg-[var(--surface-1)]/90 px-2.5 py-1 font-mono text-[11px] tabular-nums text-[var(--text-2)]">
          <span>
            {shownCount} nodes rendered
            {totalCount > shownCount ? ` (clustered from ${totalCount})` : ''}
          </span>
          {focusedId && (
            <span className="inline-flex items-center gap-1 text-[var(--accent)]">
              <Focus className="h-3 w-3" /> {focusedId}
            </span>
          )}
        </div>
      )}
    </div>
  )
}
