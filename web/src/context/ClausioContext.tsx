import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import { api } from '../api/client'
import type {
  ActivityEvent,
  AppSettings,
  DocumentSummary,
  EvalResults,
  ExtractionReport,
  KBView,
  Provenance,
} from '../types/clausio'

export type ThemeMode = 'dark' | 'light'
export type DensityMode = 'comfortable' | 'compact'

export interface ToastItem {
  id: string
  title: string
  description?: string
  variant?: 'info' | 'success' | 'warning' | 'danger'
}

interface SourceTarget {
  docId: string
  clauseId?: string
  page?: number
}

interface ClausioContextValue {
  theme: ThemeMode
  setTheme: (t: ThemeMode) => void
  toggleTheme: () => void
  density: DensityMode
  setDensity: (d: DensityMode) => void
  selectedDocId: string
  setSelectedDocId: (id: string) => void
  documents: DocumentSummary[]
  kb: KBView | null
  settings: AppSettings | null
  evalResults: EvalResults | null
  extractionReports: Record<string, ExtractionReport>
  activity: ActivityEvent[]
  loadingWorkspace: boolean
  workspaceError: string | null
  refreshWorkspace: () => Promise<void>
  toasts: ToastItem[]
  pushToast: (t: Omit<ToastItem, 'id'>) => void
  dismissToast: (id: string) => void
  sourceTarget: SourceTarget | null
  openSourceViewer: (prov: Pick<Provenance, 'doc_id' | 'clause_id' | 'page'> | SourceTarget) => void
  closeSourceViewer: () => void
  commandOpen: boolean
  setCommandOpen: (v: boolean) => void
  shortcutsOpen: boolean
  setShortcutsOpen: (v: boolean) => void
}

const ClausioContext = createContext<ClausioContextValue | null>(null)

export function ClausioProvider({ children }: { children: ReactNode }) {
  const [theme, setThemeState] = useState<ThemeMode>(() => {
    const saved = typeof window !== 'undefined' ? window.localStorage.getItem('clausio.theme') : null
    return saved === 'light' ? 'light' : 'dark'
  })
  const [density, setDensityState] = useState<DensityMode>(() => {
    const saved = typeof window !== 'undefined' ? window.localStorage.getItem('clausio.density') : null
    return saved === 'compact' ? 'compact' : 'comfortable'
  })
  const [selectedDocId, setSelectedDocId] = useState<string>('all')
  const [documents, setDocuments] = useState<DocumentSummary[]>([])
  const [kb, setKb] = useState<KBView | null>(null)
  const [settings, setSettings] = useState<AppSettings | null>(null)
  const [evalResults, setEvalResults] = useState<EvalResults | null>(null)
  const [extractionReports, setExtractionReports] = useState<Record<string, ExtractionReport>>({})
  const [activity, setActivity] = useState<ActivityEvent[]>([])
  const [loadingWorkspace, setLoadingWorkspace] = useState<boolean>(true)
  const [workspaceError, setWorkspaceError] = useState<string | null>(null)
  const [toasts, setToasts] = useState<ToastItem[]>([])
  const [sourceTarget, setSourceTarget] = useState<SourceTarget | null>(null)
  const [commandOpen, setCommandOpen] = useState<boolean>(false)
  const [shortcutsOpen, setShortcutsOpen] = useState<boolean>(false)

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme)
    window.localStorage.setItem('clausio.theme', theme)
  }, [theme])

  useEffect(() => {
    document.documentElement.setAttribute('data-density', density)
    window.localStorage.setItem('clausio.density', density)
  }, [density])

  const setTheme = useCallback((t: ThemeMode) => setThemeState(t), [])
  const toggleTheme = useCallback(() => {
    setThemeState((prev) => (prev === 'dark' ? 'light' : 'dark'))
  }, [])
  const setDensity = useCallback((d: DensityMode) => setDensityState(d), [])

  const pushToast = useCallback((t: Omit<ToastItem, 'id'>) => {
    const id = `toast_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`
    setToasts((prev) => [...prev.slice(-3), { ...t, id }])
    window.setTimeout(() => {
      setToasts((prev) => prev.filter((x) => x.id !== id))
    }, 4200)
  }, [])

  const dismissToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((x) => x.id !== id))
  }, [])

  const refreshWorkspace = useCallback(async () => {
    setLoadingWorkspace(true)
    setWorkspaceError(null)
    try {
      const [docs, kbView, setgs, evRes, extReps, acts] = await Promise.all([
        api.getDocuments(),
        api.getKB(),
        api.getSettings(),
        api.getEvalResults().catch(() => null),
        api.getExtractionReport().catch(() => ({})),
        api.getActivity().catch(() => []),
      ])
      setDocuments(docs)
      setKb(kbView)
      setSettings(setgs)
      if (evRes) setEvalResults(evRes)
      setExtractionReports(extReps)
      setActivity(acts)
    } catch (err) {
      setWorkspaceError(err instanceof Error ? err.message : 'Failed to connect to Clausio API')
    } finally {
      setLoadingWorkspace(false)
    }
  }, [])

  useEffect(() => {
    void refreshWorkspace()
  }, [refreshWorkspace])

  const openSourceViewer = useCallback(
    (prov: Pick<Provenance, 'doc_id' | 'clause_id' | 'page'> | SourceTarget) => {
      if ('docId' in prov) {
        setSourceTarget(prov)
      } else {
        setSourceTarget({
          docId: prov.doc_id || documents[0]?.id || '',
          clauseId: prov.clause_id,
          page: prov.page,
        })
      }
    },
    [documents],
  )

  const closeSourceViewer = useCallback(() => setSourceTarget(null), [])

  const value = useMemo<ClausioContextValue>(
    () => ({
      theme,
      setTheme,
      toggleTheme,
      density,
      setDensity,
      selectedDocId,
      setSelectedDocId,
      documents,
      kb,
      settings,
      evalResults,
      extractionReports,
      activity,
      loadingWorkspace,
      workspaceError,
      refreshWorkspace,
      toasts,
      pushToast,
      dismissToast,
      sourceTarget,
      openSourceViewer,
      closeSourceViewer,
      commandOpen,
      setCommandOpen,
      shortcutsOpen,
      setShortcutsOpen,
    }),
    [
      theme,
      setTheme,
      toggleTheme,
      density,
      setDensity,
      selectedDocId,
      documents,
      kb,
      settings,
      evalResults,
      extractionReports,
      activity,
      loadingWorkspace,
      workspaceError,
      refreshWorkspace,
      toasts,
      pushToast,
      dismissToast,
      sourceTarget,
      openSourceViewer,
      closeSourceViewer,
      commandOpen,
      shortcutsOpen,
    ],
  )

  return <ClausioContext.Provider value={value}>{children}</ClausioContext.Provider>
}

export function useClausio(): ClausioContextValue {
  const ctx = useContext(ClausioContext)
  if (!ctx) throw new Error('useClausio must be used inside ClausioProvider')
  return ctx
}
