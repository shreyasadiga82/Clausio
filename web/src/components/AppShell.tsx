import {
  BarChart3,
  BookOpen,
  Code2,
  FlaskConical,
  Home,
  Keyboard,
  MessageSquare,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Search,
  Settings,
  ShieldAlert,
  Sun,
  UploadCloud,
} from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'
import { useClausio } from '../context/ClausioContext'
import type { RouteKey } from './CommandPalette'
import { SourceViewerDrawer } from './SourceViewerDrawer'
import { Modal, ToastViewport } from './ui/Overlays'
import { Badge, Select } from './ui/Primitives'

interface NavItem {
  id: RouteKey
  label: string
  shortcut?: string
  icon: ReactNode
}

const NAV_ITEMS: NavItem[] = [
  { id: 'home', label: 'Home', shortcut: 'G H', icon: <Home className="h-4 w-4" /> },
  { id: 'ask', label: 'Ask', shortcut: 'G A', icon: <MessageSquare className="h-4 w-4" /> },
  { id: 'kb', label: 'Knowledge Base', shortcut: 'G K', icon: <BookOpen className="h-4 w-4" /> },
  { id: 'rules', label: 'Rule Studio', shortcut: 'G R', icon: <Code2 className="h-4 w-4" /> },
  {
    id: 'whatif',
    label: 'What-If Simulator',
    shortcut: 'G W',
    icon: <FlaskConical className="h-4 w-4" />,
  },
  { id: 'consistency', label: 'Consistency', shortcut: 'G C', icon: <ShieldAlert className="h-4 w-4" /> },
  { id: 'eval', label: 'Evaluation', shortcut: 'G E', icon: <BarChart3 className="h-4 w-4" /> },
  { id: 'upload', label: 'Upload Docs', shortcut: 'G U', icon: <UploadCloud className="h-4 w-4" /> },
  { id: 'settings', label: 'Settings', shortcut: 'G S', icon: <Settings className="h-4 w-4" /> },
]

export function AppShell({
  route,
  onNavigate,
  children,
}: {
  route: RouteKey
  onNavigate: (r: RouteKey) => void
  children: ReactNode
}) {
  const {
    theme,
    toggleTheme,
    documents,
    selectedDocId,
    setSelectedDocId,
    kb,
    settings,
    setCommandOpen,
    shortcutsOpen,
    setShortcutsOpen,
  } = useClausio()

  const [collapsed, setCollapsed] = useState(false)

  // Global keyboard shortcuts: Cmd/Ctrl+K, '/', '?', and 'G + key' navigation
  useEffect(() => {
    let gPrefix = false
    let gTimer: number | undefined

    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null
      const inInput =
        target &&
        (target.tagName === 'INPUT' ||
          target.tagName === 'TEXTAREA' ||
          target.isContentEditable ||
          target.closest('.cm-editor'))

      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        setCommandOpen(true)
        return
      }
      if (inInput) return

      if (e.key === '/') {
        const askEl = document.querySelector<HTMLElement>('[data-clausio-ask-input]')
        if (askEl) {
          e.preventDefault()
          askEl.focus()
        } else {
          e.preventDefault()
          onNavigate('ask')
        }
        return
      }

      if (e.key === '?') {
        e.preventDefault()
        setShortcutsOpen(true)
        return
      }

      const k = e.key.toLowerCase()
      if (k === 'g' && !gPrefix) {
        gPrefix = true
        window.clearTimeout(gTimer)
        gTimer = window.setTimeout(() => {
          gPrefix = false
        }, 900)
        return
      }

      if (gPrefix) {
        gPrefix = false
        window.clearTimeout(gTimer)
        const map: Record<string, RouteKey> = {
          h: 'home',
          a: 'ask',
          k: 'kb',
          r: 'rules',
          w: 'whatif',
          c: 'consistency',
          e: 'eval',
          u: 'upload',
          s: 'settings',
        }
        if (map[k]) {
          e.preventDefault()
          onNavigate(map[k])
        }
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => {
      window.removeEventListener('keydown', onKeyDown)
      window.clearTimeout(gTimer)
    }
  }, [onNavigate, setCommandOpen, setShortcutsOpen])

  const docOptions = [
    { value: 'all', label: `All documents (${documents.length})` },
    ...documents.map((d) => ({ value: d.id, label: d.id })),
  ]

  const llmEnabled = Boolean(settings?.llm?.enabled)

  return (
    <div className="flex min-h-screen bg-[var(--bg)] text-[var(--text-1)]">
      {/* Sidebar */}
      <aside
        aria-label="Primary navigation"
        className={`sticky top-0 flex h-screen shrink-0 flex-col justify-between border-r border-[var(--border)] bg-[var(--surface-1)] transition-all duration-200 ${
          collapsed ? 'w-16' : 'w-[232px]'
        }`}
      >
        <div>
          <div className="flex h-14 items-center justify-between border-b border-[var(--border)] px-3.5">
            <button
              type="button"
              onClick={() => onNavigate('home')}
              className="flex items-center gap-2.5 cursor-pointer"
            >
              <svg
                viewBox="0 0 28 28"
                className="h-7 w-7 shrink-0"
                aria-hidden="true"
                fill="none"
              >
                <path
                  d="M14 2L24.5 8V20L14 26L3.5 20V8L14 2Z"
                  stroke="var(--accent)"
                  strokeWidth="2.2"
                  fill="var(--accent-soft)"
                />
                <path
                  d="M17.5 10.5A5 5 0 1 0 17.5 17.5"
                  stroke="var(--text-1)"
                  strokeWidth="2.2"
                  strokeLinecap="round"
                />
              </svg>
              {!collapsed && (
                <span className="text-[15px] font-semibold tracking-[-0.02em] text-[var(--text-1)]">
                  Clausio
                </span>
              )}
            </button>
            <button
              type="button"
              aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
              onClick={() => setCollapsed((v) => !v)}
              className="rounded-[8px] p-1 text-[var(--text-3)] hover:bg-[var(--surface-2)] hover:text-[var(--text-1)] cursor-pointer"
            >
              {collapsed ? (
                <PanelLeftOpen className="h-4 w-4" />
              ) : (
                <PanelLeftClose className="h-4 w-4" />
              )}
            </button>
          </div>

          <nav className="space-y-1 p-2.5">
            {NAV_ITEMS.map((item) => {
              const active = route === item.id
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => onNavigate(item.id)}
                  title={collapsed ? item.label : undefined}
                  aria-current={active ? 'page' : undefined}
                  className={`flex w-full items-center justify-between rounded-[10px] px-2.5 py-2 text-[13px] font-medium transition-colors cursor-pointer ${
                    active
                      ? 'bg-[var(--accent-soft)] text-[var(--accent)] border border-[var(--accent)]/25'
                      : 'text-[var(--text-2)] hover:bg-[var(--surface-2)] hover:text-[var(--text-1)] border border-transparent'
                  }`}
                >
                  <span className="flex items-center gap-2.5 truncate">
                    {item.icon}
                    {!collapsed && <span>{item.label}</span>}
                  </span>
                  {!collapsed && item.shortcut && (
                    <span className="font-mono text-[10px] text-[var(--text-3)]">
                      {item.shortcut}
                    </span>
                  )}
                </button>
              )
            })}
          </nav>
        </div>

        {/* Bottom status & LLM indicator (no Upgrade/Pro or user avatar) */}
        <div className="space-y-2 border-t border-[var(--border)] p-3">
          {!collapsed ? (
            <>
              <div
                className={`flex items-center justify-between rounded-[8px] border px-2.5 py-1.5 text-[11px] font-medium ${
                  llmEnabled
                    ? 'border-[var(--warning)]/35 bg-[var(--warning-soft)] text-[var(--warning)]'
                    : 'border-[var(--border)] bg-[var(--surface-2)] text-[var(--text-3)]'
                }`}
              >
                <span>{llmEnabled ? 'LLM: On, rephrase only' : 'LLM: Off'}</span>
              </div>
              <div className="flex items-center justify-between px-1 font-mono text-[11px] text-[var(--text-3)]">
                <span>v0.1.0</span>
                <span className="inline-flex items-center gap-1.5 text-[var(--text-2)]">
                  <span className="h-1.5 w-1.5 rounded-full bg-[var(--success)]" /> Offline Ready
                </span>
              </div>
            </>
          ) : (
            <div className="flex flex-col items-center gap-2">
              <span
                title={llmEnabled ? 'LLM: On, rephrase only' : 'LLM: Off'}
                className={`h-2 w-2 rounded-full ${
                  llmEnabled ? 'bg-[var(--warning)]' : 'bg-[var(--text-3)]'
                }`}
              />
              <span
                title="Offline Ready"
                className="h-2 w-2 rounded-full bg-[var(--success)]"
              />
            </div>
          )}
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Glass TopBar (no avatar) */}
        <header className="sticky top-0 z-30 flex h-14 items-center justify-between gap-3 border-b glass-surface px-4 md:px-6">
          <div className="flex min-w-0 flex-1 items-center gap-3">
            <button
              type="button"
              onClick={() => setCommandOpen(true)}
              className="flex h-9 w-full max-w-md items-center justify-between gap-2 rounded-[10px] border border-[var(--border)] bg-[var(--surface-2)] px-3 text-[13px] text-[var(--text-3)] transition-colors hover:border-[var(--border-strong)] hover:text-[var(--text-2)] cursor-pointer"
            >
              <span className="flex items-center gap-2 truncate">
                <Search className="h-3.5 w-3.5 shrink-0" />
                <span className="truncate">Search clauses, concepts, rules, or ask...</span>
              </span>
              <kbd className="rounded bg-[var(--surface-3)] px-1.5 py-0.5 font-mono text-[10px] text-[var(--text-2)]">
                Ctrl K
              </kbd>
            </button>
          </div>

          <div className="flex items-center gap-2.5 shrink-0">
            <Select
              value={selectedDocId}
              onValueChange={setSelectedDocId}
              options={docOptions}
              ariaLabel="Filter workspace document scope"
              className="hidden sm:inline-flex"
            />
            <Badge tone="neutral" mono>
              KB v{kb?.version ?? 0}
            </Badge>
            <button
              type="button"
              onClick={() => setShortcutsOpen(true)}
              aria-label="Keyboard shortcuts"
              title="Keyboard shortcuts (?)"
              className="flex h-9 w-9 items-center justify-center rounded-[10px] border border-[var(--border)] bg-[var(--surface-2)] text-[var(--text-2)] hover:border-[var(--border-strong)] hover:text-[var(--text-1)] cursor-pointer"
            >
              <Keyboard className="h-4 w-4" />
            </button>
            <button
              type="button"
              onClick={toggleTheme}
              aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
              title={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
              className="flex h-9 w-9 items-center justify-center rounded-[10px] border border-[var(--border)] bg-[var(--surface-2)] text-[var(--text-2)] hover:border-[var(--border-strong)] hover:text-[var(--text-1)] cursor-pointer"
            >
              {theme === 'dark' ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
          </div>
        </header>

        <main className="mx-auto w-full max-w-[1440px] flex-1 px-4 py-6 md:px-6">{children}</main>
      </div>

      <SourceViewerDrawer />
      <ToastViewport />

      <Modal
        open={shortcutsOpen}
        onOpenChange={setShortcutsOpen}
        title="Keyboard Shortcuts"
        description="Keyboard-first controls across all Clausio reasoning workspaces."
        maxWidth="max-w-md"
      >
        <div className="space-y-2 text-[13px]">
          {[
            ['Ctrl / Cmd + K', 'Open Command Palette'],
            ['/', 'Focus Ask input box'],
            ['?', 'Open this shortcuts reference'],
            ['G then H / A / K', 'Home / Ask / Knowledge Base'],
            ['G then R / W / C', 'Rule Studio / What-If / Consistency'],
            ['G then E / U / S', 'Evaluation / Upload / Settings'],
            ['A / E / R / J / K', 'Review Queue: Accept / Edit / Reject / Next / Prev'],
          ].map(([keys, desc]) => (
            <div
              key={keys}
              className="flex items-center justify-between rounded-[8px] border border-[var(--border)] bg-[var(--surface-2)] px-3 py-2"
            >
              <span className="text-[var(--text-2)]">{desc}</span>
              <kbd className="rounded bg-[var(--surface-3)] px-2 py-0.5 font-mono text-[11px] text-[var(--accent)]">
                {keys}
              </kbd>
            </div>
          ))}
        </div>
      </Modal>
    </div>
  )
}
