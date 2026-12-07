import { useState } from 'react'
import { ChevronDown, ChevronRight, FileText } from 'lucide-react'
import type { ProofNode, Provenance } from '../types/clausio'

interface Props {
  node: ProofNode
  depth?: number
  onSelectSource?: (src: Provenance) => void
}

const STATUS_BADGE: Record<ProofNode['status'], string> = {
  proved: 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30',
  fact: 'bg-sky-500/15 text-sky-400 border-sky-500/30',
  builtin: 'bg-violet-500/15 text-violet-400 border-violet-500/30',
  naf: 'bg-amber-500/15 text-amber-400 border-amber-500/30',
  defeated: 'bg-rose-500/15 text-rose-400 border-rose-500/30',
  failed: 'bg-rose-500/15 text-rose-400 border-rose-500/30',
}

export function ProofTreeView({ node, depth = 0, onSelectSource }: Props) {
  const [open, setOpen] = useState(depth < 3)
  const hasChildren = node.children.length > 0

  return (
    <div className="text-sm">
      <div className="flex items-start gap-2 rounded-lg border border-slate-700/60 bg-slate-900/50 px-3 py-2 my-1">
        {hasChildren ? (
          <button
            type="button"
            onClick={() => setOpen(!open)}
            aria-label={open ? 'Collapse proof branch' : 'Expand proof branch'}
            className="mt-0.5 text-slate-400 hover:text-white"
          >
            {open ? <ChevronDown className="w-4 h-4" /> : <ChevronRight className="w-4 h-4" />}
          </button>
        ) : (
          <span className="w-4 h-4 mt-0.5 inline-block text-center text-slate-600">•</span>
        )}
        <div className="flex-1 min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <code className="font-mono text-xs text-slate-100 break-all">{node.goal}</code>
            <span
              className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium ${STATUS_BADGE[node.status]}`}
            >
              {node.status}
            </span>
            {node.rule_id && (
              <span className="text-[11px] text-slate-400 font-mono">
                {node.rule_id} (p={node.rule_priority ?? 1})
              </span>
            )}
            {node.source && node.source.clause_id && (
              <button
                type="button"
                onClick={() => node.source && onSelectSource?.(node.source)}
                className="inline-flex items-center gap-1 rounded bg-slate-800 px-1.5 py-0.5 text-[11px] text-indigo-300 hover:bg-indigo-500/20"
              >
                <FileText className="w-3 h-3" />
                {node.source.doc_id || 'doc'} §{node.source.clause_id}
              </button>
            )}
          </div>
          {node.note && <p className="mt-0.5 text-xs text-slate-400">{node.note}</p>}
        </div>
      </div>

      {hasChildren && open && (
        <div className="ml-5 border-l border-slate-700/70 pl-3">
          {node.children.map((child, idx) => (
            <ProofTreeView
              key={`${child.goal}-${idx}`}
              node={child}
              depth={depth + 1}
              onSelectSource={onSelectSource}
            />
          ))}
        </div>
      )}
    </div>
  )
}
