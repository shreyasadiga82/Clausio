import { useState } from 'react'
import {
  BarChart3,
  BookOpen,
  Code2,
  FolderOpen,
  MessageSquare,
  Moon,
  Network,
  Settings as SettingsIcon,
  ShieldAlert,
  Sliders,
  Sun,
} from 'lucide-react'
import { AskPage } from './pages/AskPage'
import { ConsistencyPage } from './pages/ConsistencyPage'
import { EvalDashboardPage } from './pages/EvalDashboardPage'
import { KBExplorerPage } from './pages/KBExplorerPage'
import { RuleStudioPage } from './pages/RuleStudioPage'
import { SettingsPage } from './pages/SettingsPage'
import { WhatIfPage } from './pages/WhatIfPage'
import { WorkspacePage } from './pages/WorkspacePage'

type TabId =
  | 'workspace'
  | 'kb'
  | 'rules'
  | 'ask'
  | 'whatif'
  | 'consistency'
  | 'eval'
  | 'settings'

const NAV_ITEMS: { id: TabId; label: string; icon: typeof FolderOpen }[] = [
  { id: 'workspace', label: 'Workspace', icon: FolderOpen },
  { id: 'kb', label: 'KB Explorer', icon: Network },
  { id: 'rules', label: 'Rule Studio', icon: Code2 },
  { id: 'ask', label: 'Ask & Proofs', icon: MessageSquare },
  { id: 'whatif', label: 'What-If Simulator', icon: Sliders },
  { id: 'consistency', label: 'Consistency', icon: ShieldAlert },
  { id: 'eval', label: 'Evaluation', icon: BarChart3 },
  { id: 'settings', label: 'Settings', icon: SettingsIcon },
]

export function App() {
  const [tab, setTab] = useState<TabId>('ask')
  const [dark, setDark] = useState(true)
  const [activeDocId, setActiveDocId] = useState<string | null>(null)
  const [highlightClauseId, setHighlightClauseId] = useState<string | null>(null)
  const [kbNonce, setKbNonce] = useState(0)

  const navigateToClause = (docId: string, clauseId: string) => {
    setActiveDocId(docId)
    setHighlightClauseId(clauseId)
    setTab('workspace')
  }

  return (
    <div className={dark ? 'min-h-screen bg-slate-950 text-slate-100' : 'min-h-screen bg-slate-100 text-slate-900'}>
      <header className="border-b border-slate-800 bg-slate-950/90 backdrop-blur sticky top-0 z-20 px-4 lg:px-6 py-3 flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="h-8 w-8 rounded-lg bg-emerald-600 flex items-center justify-center text-white">
            <BookOpen className="w-4 h-4" />
          </div>
          <div>
            <h1 className="text-base font-bold tracking-tight text-white">Clausio</h1>
            <p className="text-[11px] text-slate-400">
              Explainable Logic Document QA · Zero Core NLP / Zero RAG
            </p>
          </div>
        </div>

        <button
          type="button"
          aria-label="Toggle color theme"
          onClick={() => setDark(!dark)}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-800"
        >
          {dark ? <Sun className="w-3.5 h-3.5 text-amber-400" /> : <Moon className="w-3.5 h-3.5 text-indigo-400" />}
          {dark ? 'Light' : 'Dark'}
        </button>
      </header>

      <div className="max-w-7xl mx-auto px-4 lg:px-6 py-5 grid grid-cols-1 md:grid-cols-[220px_1fr] gap-6">
        <nav aria-label="Primary navigation" className="flex md:flex-col gap-1.5 overflow-x-auto pb-2">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon
            const active = tab === item.id
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setTab(item.id)}
                className={`inline-flex items-center gap-2.5 rounded-xl px-3.5 py-2.5 text-xs font-medium whitespace-nowrap transition ${
                  active
                    ? 'bg-indigo-600 text-white shadow-sm'
                    : 'bg-slate-900/70 text-slate-300 hover:bg-slate-800 hover:text-white border border-slate-800/80'
                }`}
              >
                <Icon className="w-4 h-4 shrink-0" />
                {item.label}
              </button>
            )
          })}
        </nav>

        <main className="min-w-0">
          {tab === 'workspace' && (
            <WorkspacePage
              activeDocId={activeDocId}
              highlightClauseId={highlightClauseId}
              onSelectDoc={(id) => {
                setActiveDocId(id)
                setHighlightClauseId(null)
              }}
              onUploaded={() => setKbNonce((n) => n + 1)}
            />
          )}
          {tab === 'kb' && <KBExplorerPage key={kbNonce} onNavigateToClause={navigateToClause} />}
          {tab === 'rules' && <RuleStudioPage key={kbNonce} />}
          {tab === 'ask' && <AskPage onNavigateToClause={navigateToClause} />}
          {tab === 'whatif' && <WhatIfPage onNavigateToClause={navigateToClause} />}
          {tab === 'consistency' && <ConsistencyPage onNavigateToClause={navigateToClause} />}
          {tab === 'eval' && <EvalDashboardPage />}
          {tab === 'settings' && <SettingsPage />}
        </main>
      </div>
    </div>
  )
}

export default App
