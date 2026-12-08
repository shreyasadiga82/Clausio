import { AnimatePresence, motion, useReducedMotion } from 'framer-motion'
import { CheckCircle2, ChevronDown, ChevronRight, CircleDot, HelpCircle, ShieldAlert, XCircle } from 'lucide-react'
import { useState } from 'react'
import { api } from '../api/client'
import { useClausio } from '../context/ClausioContext'
import type { ProofNode, RuleWhyNotResponse } from '../types/clausio'
import { Button } from './ui/Primitives'

const STATUS_BADGE: Record<ProofNode['status'], { color: string; bg: string; label: string }> = {
  proved: { color: 'var(--success)', bg: 'var(--success-soft)', label: 'proved' },
  fact: { color: 'var(--info)', bg: 'var(--info-soft)', label: 'fact' },
  builtin: { color: 'var(--text-2)', bg: 'var(--surface-2)', label: 'builtin' },
  naf: { color: 'var(--warning)', bg: 'var(--warning-soft)', label: 'not' },
  defeated: { color: 'var(--danger)', bg: 'var(--danger-soft)', label: 'defeated' },
  failed: { color: 'var(--danger)', bg: 'var(--danger-soft)', label: 'failed' },
}

function StatusIcon({ status }: { status: ProofNode['status'] }) {
  if (status === 'proved') return <CheckCircle2 className="h-3.5 w-3.5 text-[var(--success)]" />
  if (status === 'defeated') return <ShieldAlert className="h-3.5 w-3.5 text-[var(--warning)]" />
  if (status === 'failed') return <XCircle className="h-3.5 w-3.5 text-[var(--danger)]" />
  return <CircleDot className="h-3.5 w-3.5 text-[var(--info)]" />
}

function TreeNode({
  node,
  depth = 0,
  onSelectNode,
  selectedGoal,
}: {
  node: ProofNode
  depth?: number
  onSelectNode?: (node: ProofNode) => void
  selectedGoal?: string | null
}) {
  const [open, setOpen] = useState(depth < 3)
  const reduced = useReducedMotion()
  const { openSourceViewer } = useClausio()
  const hasChildren = node.children && node.children.length > 0
  const st = STATUS_BADGE[node.status]
  const isDefeated = node.status === 'defeated'
  const isSelected = selectedGoal === node.goal

  return (
    <div
      className={
        depth > 0
          ? 'ml-4 border-l border-[var(--border)] pl-3'
          : ''
      }
    >
      <motion.div
        role="treeitem"
        aria-expanded={hasChildren ? open : undefined}
        onClick={() => onSelectNode?.(node)}
        initial={reduced ? false : { opacity: 0, x: -6 }}
        animate={{ opacity: 1, x: 0 }}
        transition={{ duration: 0.2, delay: Math.min(depth * 0.04, 0.2) }}
        className={`my-1.5 flex items-start gap-2 rounded-[10px] border p-2.5 text-[12px] transition-all duration-150 ${
          isDefeated
            ? 'border-[var(--danger)]/25 bg-[var(--danger-soft)]/50 opacity-80'
            : isSelected
              ? 'border-[var(--accent)] bg-[var(--accent-soft)]/50 shadow-[0_0_0_1px_rgba(94,234,212,0.2),0_6px_16px_rgba(0,0,0,0.4)]'
              : 'border-[var(--border)] bg-[var(--surface-2)] shadow-[inset_0_1px_0_rgba(255,255,255,0.04)] hover:border-[var(--border-strong)] hover:-translate-y-px'
        } ${onSelectNode ? 'cursor-pointer' : ''}`}
      >
        {hasChildren ? (
          <button
            type="button"
            aria-label={open ? 'Collapse branch' : 'Expand branch'}
            onClick={(e) => {
              e.stopPropagation()
              setOpen((v) => !v)
            }}
            className="mt-0.5 text-[var(--text-3)] hover:text-[var(--text-1)] cursor-pointer"
          >
            {open ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
          </button>
        ) : (
          <span className="mt-0.5 w-3.5" />
        )}

        <span className="mt-0.5 shrink-0">
          <StatusIcon status={node.status} />
        </span>

        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <span
              className={`font-mono break-all ${
                isDefeated ? 'line-through text-[var(--text-2)]' : 'text-[var(--text-1)]'
              }`}
            >
              {node.goal}
            </span>
            <span
              className="rounded px-1.5 py-0.5 font-mono text-[10px] uppercase"
              style={{ color: st.color, backgroundColor: st.bg }}
            >
              {st.label}
            </span>
            {node.rule_id && (
              <span className="rounded bg-[var(--surface-3)] px-1.5 py-0.5 font-mono text-[10px] text-[var(--accent)]">
                {node.rule_id}
                {node.rule_priority !== null && node.rule_priority !== undefined
                  ? ` · p${node.rule_priority}`
                  : ''}
              </span>
            )}
            {node.source?.clause_id && (
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation()
                  if (node.source) openSourceViewer(node.source)
                }}
                className="rounded bg-[var(--surface-3)] px-1.5 py-0.5 font-mono text-[10px] text-[var(--text-2)] hover:text-[var(--accent)] cursor-pointer"
              >
                {node.source.doc_id || 'doc'} · Cl. {node.source.clause_id} (p.{node.source.page})
              </button>
            )}
          </div>

          {Object.keys(node.bindings || {}).length > 0 && (
            <div className="mt-1 font-mono text-[11px] text-[var(--text-3)]">
              bindings:{' '}
              {Object.entries(node.bindings)
                .map(([k, v]) => `${k}=${v}`)
                .join(', ')}
            </div>
          )}

          {node.defeated_by && node.defeated_by.length > 0 && (
            <div className="mt-1 text-[11px] text-[var(--danger)]">
              Defeated by {node.defeated_by.join(', ')}
            </div>
          )}
          {node.note && <div className="mt-1 text-[11px] text-[var(--text-2)]">{node.note}</div>}
        </div>
      </motion.div>

      <AnimatePresence initial={false}>
        {open && hasChildren && (
          <motion.div
            initial={reduced ? false : { opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: 'auto' }}
            exit={reduced ? undefined : { opacity: 0, height: 0 }}
            transition={{ duration: 0.18, ease: [0.22, 1, 0.36, 1] }}
            className="overflow-hidden"
          >
            {node.children.map((ch, idx) => (
              <TreeNode
                key={`${ch.goal}-${idx}`}
                node={ch}
                depth={depth + 1}
                onSelectNode={onSelectNode}
                selectedGoal={selectedGoal}
              />
            ))}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}

export function ProofTreeView({
  proofs,
  sessionId = 'default',
}: {
  proofs: ProofNode[]
  sessionId?: string
}) {
  const [selected, setSelected] = useState<ProofNode | null>(null)
  const [ruleExplain, setRuleExplain] = useState<RuleWhyNotResponse | null>(null)
  const [explaining, setExplaining] = useState(false)
  const [explainErr, setExplainErr] = useState<string | null>(null)
  const { openSourceViewer } = useClausio()

  const inspectRuleWhyNot = async (node: ProofNode) => {
    if (!node.rule_id) return
    setExplaining(true)
    setExplainErr(null)
    try {
      const goalPred = node.goal.split('(', 1)[0].trim()
      const res = await api.explainRule({
        rule_id: node.rule_id,
        goal_predicate: goalPred || undefined,
        session_id: sessionId,
      })
      setRuleExplain(res)
    } catch (e) {
      setExplainErr(e instanceof Error ? e.message : 'Unable to inspect rule evaluation')
    } finally {
      setExplaining(false)
    }
  }

  if (!proofs || proofs.length === 0) {
    return (
      <div className="rounded-[12px] border border-[var(--border)] bg-[var(--surface-2)] p-4 text-[12px] text-[var(--text-3)]">
        No proof tree nodes generated for this query.
      </div>
    )
  }
  return (
    <div role="tree" aria-label="Logical derivation proof tree" className="space-y-3">
      {proofs.map((p, idx) => (
        <TreeNode
          key={`${p.goal}-${idx}`}
          node={p}
          onSelectNode={(n) => {
            setSelected(n)
            setRuleExplain(null)
            setExplainErr(null)
          }}
          selectedGoal={selected?.goal || null}
        />
      ))}
      {selected && (
        <div className="rounded-[12px] border border-[var(--accent)]/30 bg-[var(--surface-2)] p-3 text-[12px] space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-mono font-semibold text-[var(--accent)]">Selected Proof Node</span>
            {selected.rule_id && (
              <Button
                size="sm"
                variant="secondary"
                loading={explaining}
                onClick={() => void inspectRuleWhyNot(selected)}
              >
                <HelpCircle className="h-3.5 w-3.5" /> Why not this rule?
              </Button>
            )}
          </div>
          <div className="font-mono text-[var(--text-1)] break-all">{selected.goal}</div>
          {selected.source?.span_text && (
            <p className="text-[var(--text-2)]">“{selected.source.span_text}”</p>
          )}
          {explainErr && <div className="text-[11px] text-[var(--danger)]">{explainErr}</div>}
          {ruleExplain && (
            <div className="rounded-[10px] border border-[var(--border)] bg-[var(--surface-1)] p-2.5 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-mono text-[11px] font-semibold text-[var(--accent)]">
                  Rule Diagnostic · {ruleExplain.rule_id}
                </span>
                <span className="rounded bg-[var(--surface-3)] px-1.5 py-0.5 font-mono text-[10px] uppercase text-[var(--text-2)]">
                  {ruleExplain.status}
                </span>
              </div>
              <p className="text-[12px] text-[var(--text-2)]">{ruleExplain.explanation}</p>
              <pre className="overflow-x-auto rounded bg-[var(--surface-2)] p-2 font-mono text-[11px] text-[var(--text-1)]">
                {ruleExplain.dsl_text}
              </pre>
              {ruleExplain.siblings.length > 0 && (
                <div className="space-y-1">
                  <div className="font-mono text-[10px] uppercase tracking-wider text-[var(--text-3)]">
                    Competing &amp; Sibling Rules ({ruleExplain.siblings.length})
                  </div>
                  {ruleExplain.siblings.map((sib) => (
                    <div
                      key={sib.rule_id}
                      className="flex items-start justify-between gap-2 rounded border border-[var(--border)] bg-[var(--surface-2)] px-2 py-1.5 text-[11px]"
                    >
                      <div className="min-w-0">
                        <div className="font-mono font-semibold text-[var(--text-1)]">
                          {sib.rule_id} (p{sib.priority})
                        </div>
                        <div className="text-[var(--text-2)]">{sib.explanation}</div>
                      </div>
                      <button
                        type="button"
                        onClick={() =>
                          openSourceViewer({
                            docId: sib.doc_id,
                            clauseId: sib.clause_id,
                          })
                        }
                        className="shrink-0 rounded bg-[var(--surface-3)] px-1.5 py-0.5 font-mono text-[10px] text-[var(--text-2)] hover:text-[var(--accent)] cursor-pointer"
                      >
                        {sib.status} · Cl. {sib.clause_id}
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  )
}
