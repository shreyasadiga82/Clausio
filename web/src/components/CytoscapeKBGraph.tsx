import { useEffect, useRef } from 'react'
import cytoscape from 'cytoscape'
import type { KBView } from '../types/clausio'

interface GraphNodeData {
  id: string
  label: string
  kind: 'concept' | 'rule' | 'fact' | 'predicate'
  clause_id?: string
  doc_id?: string
  detail?: string
}

interface Props {
  kb: KBView
  showConcepts: boolean
  showRules: boolean
  showFacts: boolean
  searchQuery: string
  onSelectNode: (node: GraphNodeData) => void
}

export function CytoscapeKBGraph({
  kb,
  showConcepts,
  showRules,
  showFacts,
  searchQuery,
  onSelectNode,
}: Props) {
  const containerRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    if (!containerRef.current) return

    const elements: cytoscape.ElementDefinition[] = []
    const addedIds = new Set<string>()
    const q = searchQuery.trim().toLowerCase()

    const addNode = (data: GraphNodeData) => {
      if (addedIds.has(data.id)) return
      if (q && !data.label.toLowerCase().includes(q) && !data.id.toLowerCase().includes(q)) {
        return
      }
      addedIds.add(data.id)
      elements.push({ data })
    }

    if (showConcepts) {
      for (const c of kb.concepts) {
        addNode({
          id: `concept:${c.id}`,
          label: c.label,
          kind: 'concept',
          detail: `Predicate: ${c.predicate ?? c.id} | Synonyms: ${c.synonyms.join(', ')}`,
        })
      }
      for (const c of kb.concepts) {
        for (const p of c.parents) {
          if (addedIds.has(`concept:${c.id}`) && addedIds.has(`concept:${p}`)) {
            elements.push({
              data: {
                id: `isa:${c.id}->${p}`,
                source: `concept:${c.id}`,
                target: `concept:${p}`,
                label: 'is-a',
              },
            })
          }
        }
      }
    }

    if (showRules) {
      for (const r of kb.rules.slice(0, 80)) {
        const rid = `rule:${r.id}`
        addNode({
          id: rid,
          label: `${r.id} → ${r.head.predicate}`,
          kind: 'rule',
          clause_id: r.source.clause_id,
          doc_id: r.source.doc_id,
          detail: `Priority ${r.priority} (${r.kind}) · Clause ${r.source.clause_id}`,
        })
        const pid = `pred:${r.head.predicate}`
        addNode({ id: pid, label: r.head.predicate, kind: 'predicate' })
        if (addedIds.has(rid) && addedIds.has(pid)) {
          elements.push({ data: { id: `e:${rid}->${pid}`, source: rid, target: pid, label: 'concludes' } })
        }
        if (r.exception_of && addedIds.has(rid) && addedIds.has(`rule:${r.exception_of}`)) {
          elements.push({
            data: {
              id: `exc:${rid}->${r.exception_of}`,
              source: rid,
              target: `rule:${r.exception_of}`,
              label: 'exception_of',
            },
          })
        }
      }
    }

    if (showFacts) {
      for (const f of kb.facts.slice(0, 60)) {
        const fid = `fact:${f.id}`
        addNode({
          id: fid,
          label: `${f.predicate}(...)`,
          kind: 'fact',
          clause_id: f.source.clause_id,
          doc_id: f.source.doc_id,
          detail: `Truth: ${f.truth} · Clause ${f.source.clause_id}`,
        })
        const pid = `pred:${f.predicate}`
        addNode({ id: pid, label: f.predicate, kind: 'predicate' })
        if (addedIds.has(fid) && addedIds.has(pid)) {
          elements.push({ data: { id: `e:${fid}->${pid}`, source: fid, target: pid, label: 'fact' } })
        }
      }
    }

    const cy = cytoscape({
      container: containerRef.current,
      elements,
      style: [
        {
          selector: 'node',
          style: {
            label: 'data(label)',
            'font-size': '10px',
            color: '#e2e8f0',
            'text-valign': 'bottom',
            'text-margin-y': 4,
            width: 24,
            height: 24,
            'background-color': '#6366f1',
          },
        },
        { selector: 'node[kind="concept"]', style: { 'background-color': '#10b981' } },
        { selector: 'node[kind="rule"]', style: { 'background-color': '#f59e0b', shape: 'round-rectangle' } },
        { selector: 'node[kind="fact"]', style: { 'background-color': '#38bdf8', shape: 'diamond' } },
        { selector: 'node[kind="predicate"]', style: { 'background-color': '#8b5cf6' } },
        {
          selector: 'edge',
          style: {
            width: 1.5,
            'line-color': '#475569',
            'target-arrow-color': '#475569',
            'target-arrow-shape': 'triangle',
            'curve-style': 'bezier',
            label: 'data(label)',
            'font-size': '8px',
            color: '#94a3b8',
          },
        },
      ],
      layout: { name: 'cose', animate: false, padding: 20 },
    })

    cy.on('tap', 'node', (evt) => {
      onSelectNode(evt.target.data() as GraphNodeData)
    })

    return () => {
      cy.destroy()
    }
  }, [kb, showConcepts, showRules, showFacts, searchQuery, onSelectNode])

  return (
    <div
      ref={containerRef}
      aria-label="Knowledge Base Cytoscape graph"
      className="w-full h-[520px] rounded-xl border border-slate-800 bg-slate-950"
    />
  )
}
