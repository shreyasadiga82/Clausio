export function App() {
  return (
    <main className="min-h-screen bg-slate-950 text-slate-100 flex items-center justify-center p-8">
      <div className="max-w-2xl w-full rounded-2xl border border-slate-800 bg-slate-900/70 p-8 shadow-xl">
        <div className="inline-flex items-center gap-2 rounded-full bg-emerald-500/10 border border-emerald-500/30 px-3 py-1 text-xs font-medium text-emerald-300 mb-4">
          Deterministic KR + Inference Engine (Zero Core NLP/RAG)
        </div>
        <h1 className="text-3xl font-bold tracking-tight text-white">Clausio</h1>
        <p className="mt-2 text-slate-300">
          Explainable Document Question Answering System based on Knowledge Bases,
          Defeasible Logic, and Proof Trees.
        </p>
        <p className="mt-4 text-xs text-slate-400">
          Web UI scaffold initialized (Phase 0). Full interactive modules arrive in Phase 7.
        </p>
      </div>
    </main>
  )
}

export default App
