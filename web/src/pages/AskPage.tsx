import { useState } from 'react'
import { Send, FileText, HelpCircle, Terminal } from 'lucide-react'
import { api } from '../api/client'
import { ProofTreeView } from '../components/ProofTreeView'
import type { AskResponse, Fact, Provenance } from '../types/clausio'

interface Props {
  onNavigateToClause: (docId: string, clauseId: string) => void
}

const SAMPLE_QUESTIONS = [
  'Am I eligible for the End-Semester Exam with 71% attendance and approved Medical Leave?',
  'What is the minimum attendance percentage required to appear in the End-Semester Examination?',
  'What is the re-evaluation fee per course?',
  'What is the dress code for attending the annual convocation ceremony?',
  '?- exam_eligible(me, X) WITH student(me), attendance(me, 70), medical_leave_approved(me).',
]

export function AskPage({ onNavigateToClause }: Props) {
  const [question, setQuestion] = useState('')
  const [turns, setTurns] = useState<{ q: string; resp: AskResponse }[]>([])
  const [sessionFacts, setSessionFacts] = useState<Fact[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const submitQuestion = async (qText: string) => {
    const trimmed = qText.trim()
    if (!trimmed) return
    setLoading(true)
    setError('')
    try {
      const resp = await api.ask(trimmed, 'web_session')
      setTurns((prev) => [...prev, { q: trimmed, resp }])
      setSessionFacts(resp.session_facts)
      setQuestion('')
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setLoading(false)
    }
  }

  const handleCitationClick = (c: Provenance) => {
    if (c.doc_id && c.clause_id) {
      onNavigateToClause(c.doc_id, c.clause_id)
    }
  }

  return (
    <div className="grid grid-cols-1 lg:grid-cols-4 gap-6">
      <div className="lg:col-span-3 space-y-4">
        <form
          onSubmit={(e) => {
            e.preventDefault()
            void submitQuestion(question)
          }}
          className="flex gap-2"
        >
          <input
            type="text"
            aria-label="Ask a policy question or enter typed query"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Ask a question (or type `?- pred(me, X) WITH ...`)"
            className="flex-1 rounded-xl border border-slate-700 bg-slate-900 px-4 py-2.5 text-sm text-white placeholder-slate-400 focus:outline-none focus:border-indigo-500"
          />
          <button
            type="submit"
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
          >
            <Send className="w-4 h-4" /> Ask
          </button>
        </form>

        <div className="flex flex-wrap gap-2">
          {SAMPLE_QUESTIONS.map((sq, idx) => (
            <button
              key={idx}
              type="button"
              onClick={() => void submitQuestion(sq)}
              className="rounded-lg border border-slate-800 bg-slate-900/70 px-2.5 py-1 text-xs text-slate-300 hover:border-indigo-500/60 hover:text-white text-left"
            >
              {sq.length > 64 ? `${sq.slice(0, 61)}...` : sq}
            </button>
          ))}
        </div>

        {error && (
          <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-2 text-xs text-rose-300">
            {error}
          </div>
        )}

        <div className="space-y-4">
          {turns.map((turn, idx) => {
            const card = turn.resp.answer_card
            return (
              <article key={idx} className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
                  <p className="text-sm font-medium text-indigo-200">{turn.q}</p>
                  <div className="flex items-center gap-2">
                    <span className="rounded-full bg-slate-800 px-2.5 py-0.5 text-xs font-semibold uppercase text-slate-200">
                      {card.verdict}
                    </span>
                    <span
                      className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                        card.confidence.band === 'High'
                          ? 'bg-emerald-500/20 text-emerald-300'
                          : card.confidence.band === 'Medium'
                            ? 'bg-amber-500/20 text-amber-300'
                            : 'bg-rose-500/20 text-rose-300'
                      }`}
                    >
                      {card.confidence.band} ({card.confidence.score.toFixed(2)})
                    </span>
                  </div>
                </div>

                <p className="text-base font-semibold text-white">{card.one_line_answer}</p>

                {turn.resp.needs_clarification && turn.resp.clarification_options.length > 0 && (
                  <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-xs text-amber-200 space-y-2">
                    <div className="flex items-center gap-1.5 font-semibold">
                      <HelpCircle className="w-4 h-4" /> Clarification Needed
                    </div>
                    <div className="flex flex-wrap gap-2">
                      {turn.resp.clarification_options.map((opt) => (
                        <button
                          key={opt}
                          type="button"
                          onClick={() => void submitQuestion(`${turn.q} (${opt})`)}
                          className="rounded bg-amber-600/30 px-2.5 py-1 hover:bg-amber-600/50"
                        >
                          {opt}
                        </button>
                      ))}
                    </div>
                  </div>
                )}

                {card.llm_rephrased && (
                  <div className="rounded-lg border border-cyan-500/30 bg-cyan-500/10 p-3 text-xs text-cyan-100">
                    <div className="font-semibold text-cyan-300 mb-1">{card.llm_label}</div>
                    <p>{card.llm_rephrased}</p>
                  </div>
                )}

                <details className="rounded-lg border border-slate-800 bg-slate-950/50 p-3" open>
                  <summary className="cursor-pointer text-xs font-semibold text-slate-300 flex items-center gap-1.5">
                    <Terminal className="w-3.5 h-3.5 text-indigo-400" /> How I understood your question
                  </summary>
                  <div className="mt-2 space-y-1 text-xs text-slate-400 font-mono">
                    <div>Query: {turn.resp.query_text}</div>
                    <div>Intent: {String(card.understood_summary.intent ?? 'lookup')}</div>
                  </div>
                </details>

                {card.citations.length > 0 && (
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <span className="text-slate-400 font-medium">Citations:</span>
                    {card.citations.map((c, ci) => (
                      <button
                        key={ci}
                        type="button"
                        onClick={() => handleCitationClick(c)}
                        className="inline-flex items-center gap-1 rounded-md border border-indigo-500/30 bg-indigo-500/10 px-2 py-1 text-indigo-300 hover:bg-indigo-500/20"
                      >
                        <FileText className="w-3 h-3" />
                        {api.formatCitationLabel(c)}
                      </button>
                    ))}
                  </div>
                )}

                {card.applicable_exceptions.length > 0 && (
                  <div className="text-xs text-amber-300">
                    Exceptions applied: {card.applicable_exceptions.join('; ')}
                  </div>
                )}

                {card.proof_trees.length > 0 && (
                  <details className="rounded-lg border border-slate-800 bg-slate-950/40 p-3">
                    <summary className="cursor-pointer text-xs font-semibold text-slate-300">
                      Proof Tree ({card.proof_trees.length})
                    </summary>
                    <div className="mt-2">
                      {card.proof_trees.map((pt, pi) => (
                        <ProofTreeView key={pi} node={pt} onSelectSource={handleCitationClick} />
                      ))}
                    </div>
                  </details>
                )}
              </article>
            )
          })}
        </div>
      </div>

      <aside className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-3 h-fit">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold">Session Facts ({sessionFacts.length})</h2>
          {sessionFacts.length > 0 && (
            <button
              type="button"
              onClick={() => void submitQuestion('reset')}
              className="text-xs text-rose-400 hover:underline"
            >
              Clear
            </button>
          )}
        </div>
        {sessionFacts.length === 0 ? (
          <p className="text-xs text-slate-400">
            Facts you provide (e.g. &ldquo;my attendance is 72%&rdquo;) persist across turns here.
          </p>
        ) : (
          <ul className="space-y-1.5 text-xs font-mono">
            {sessionFacts.map((f) => (
              <li key={f.id} className="rounded border border-slate-800 bg-slate-950 px-2.5 py-1.5 text-emerald-300">
                {f.predicate}({f.args.map((a) => String(a.value ?? a.name ?? '')).join(', ')})
              </li>
            ))}
          </ul>
        )}
      </aside>
    </div>
  )
}
