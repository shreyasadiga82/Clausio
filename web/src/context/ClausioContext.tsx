import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react'
import { api } from '../api/client'
import type {
  ActivityEvent,
  AppSettings,
  AskableSummary,
  AuthStatus,
  AuthUser,
  DocumentSummary,
  EvalResults,
  ExtractionReport,
  KBView,
  Provenance,
  QAHistoryItem,
  SyncEventPayload,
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
  authStatus: AuthStatus | null
  currentUser: AuthUser | null
  isAdmin: boolean
  loadingAuth: boolean
  refreshAuth: () => Promise<AuthStatus | null>
  logout: () => Promise<void>
  selectedDocId: string
  setSelectedDocId: (id: string) => void
  documents: DocumentSummary[]
  kb: KBView | null
  askableSummary: AskableSummary | null
  history: QAHistoryItem[]
  settings: AppSettings | null
  evalResults: EvalResults | null
  extractionReports: Record<string, ExtractionReport>
  activity: ActivityEvent[]
  loadingWorkspace: boolean
  workspaceError: string | null
  syncRevision: number
  liveSynced: boolean
  refreshWorkspace: (silent?: boolean) => Promise<void>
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
  const [authStatus, setAuthStatus] = useState<AuthStatus | null>(null)
  const [loadingAuth, setLoadingAuth] = useState<boolean>(true)
  const [selectedDocId, setSelectedDocId] = useState<string>('all')
  const [documents, setDocuments] = useState<DocumentSummary[]>([])
  const [kb, setKb] = useState<KBView | null>(null)
  const [askableSummary, setAskableSummary] = useState<AskableSummary | null>(null)
  const [history, setHistory] = useState<QAHistoryItem[]>([])
  const [settings, setSettings] = useState<AppSettings | null>(null)
  const [evalResults, setEvalResults] = useState<EvalResults | null>(null)
  const [extractionReports, setExtractionReports] = useState<Record<string, ExtractionReport>>({})
  const [activity, setActivity] = useState<ActivityEvent[]>([])
  const [loadingWorkspace, setLoadingWorkspace] = useState<boolean>(false)
  const [workspaceError, setWorkspaceError] = useState<string | null>(null)
  const [syncRevision, setSyncRevision] = useState<number>(1)
  const [liveSynced, setLiveSynced] = useState<boolean>(false)
  const [toasts, setToasts] = useState<ToastItem[]>([])
  const [sourceTarget, setSourceTarget] = useState<SourceTarget | null>(null)
  const [commandOpen, setCommandOpen] = useState<boolean>(false)
  const [shortcutsOpen, setShortcutsOpen] = useState<boolean>(false)

  const currentUser = authStatus?.authenticated ? authStatus.user : null
  const isAdmin = currentUser?.role === 'admin'
  const lastRevRef = useRef<number>(0)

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

  const clearWorkspaceState = useCallback(() => {
    setDocuments([])
    setKb(null)
    setAskableSummary(null)
    setHistory([])
    setSettings(null)
    setEvalResults(null)
    setExtractionReports({})
    setActivity([])
    setLiveSynced(false)
  }, [])

  const refreshAuth = useCallback(async () => {
    try {
      const status = await api.getAuthStatus()
      setAuthStatus(status)
      setSyncRevision(status.workspace_revision)
      lastRevRef.current = status.workspace_revision
      if (!status.authenticated) {
        clearWorkspaceState()
      }
      return status
    } catch (err) {
      setWorkspaceError(err instanceof Error ? err.message : 'Unable to reach Clausio API')
      return null
    } finally {
      setLoadingAuth(false)
    }
  }, [clearWorkspaceState])

  const refreshWorkspace = useCallback(
    async (silent = false) => {
      if (!currentUser) return
      if (!silent) setLoadingWorkspace(true)
      setWorkspaceError(null)
      try {
        if (currentUser.role === 'admin') {
          const [docs, askable, hist, acts, kbView, setgs, evRes, extReps] = await Promise.all([
            api.getDocuments(),
            api.getAskableSummary(),
            api.getHistory(100).catch(() => []),
            api.getActivity().catch(() => []),
            api.getKB(),
            api.getSettings(),
            api.getEvalResults().catch(() => null),
            api.getExtractionReport().catch(() => ({})),
          ])
          setDocuments(docs)
          setAskableSummary(askable)
          setHistory(hist)
          setActivity(acts)
          setKb(kbView)
          setSettings(setgs)
          if (evRes) setEvalResults(evRes)
          setExtractionReports(extReps)
          setSyncRevision(askable.sync_revision)
        } else {
          // Strict least-privilege: standard user fetches only user-scoped routes (zero 403s)
          const [docs, askable, hist, acts] = await Promise.all([
            api.getDocuments(),
            api.getAskableSummary(),
            api.getHistory(100).catch(() => []),
            api.getActivity().catch(() => []),
          ])
          setDocuments(docs)
          setAskableSummary(askable)
          setHistory(hist)
          setActivity(acts)
          setKb(null)
          setSettings(null)
          setEvalResults(null)
          setExtractionReports({})
          setSyncRevision(askable.sync_revision)
        }
      } catch (err) {
        setWorkspaceError(err instanceof Error ? err.message : 'Failed to sync workspace')
      } finally {
        if (!silent) setLoadingWorkspace(false)
      }
    },
    [currentUser],
  )

  useEffect(() => {
    void refreshAuth()
  }, [refreshAuth])

  useEffect(() => {
    if (currentUser) {
      void refreshWorkspace()
    }
  }, [currentUser, refreshWorkspace])

  // Real-time Server-Sent Events synchronization across Admin and User sessions
  useEffect(() => {
    if (!currentUser) {
      setLiveSynced(false)
      return
    }
    const es = new EventSource(api.eventsStreamUrl, { withCredentials: true })

    es.addEventListener('hello', (evt) => {
      try {
        const data = JSON.parse((evt as MessageEvent).data) as { revision?: number }
        if (typeof data.revision === 'number') {
          setSyncRevision(data.revision)
          if (lastRevRef.current && data.revision > lastRevRef.current) {
            void refreshWorkspace(true)
          }
          lastRevRef.current = data.revision
        }
      } catch {
        // Ignore parse glitches
      }
      setLiveSynced(true)
    })

    es.addEventListener('workspace_sync', (evt) => {
      setLiveSynced(true)
      try {
        const payload = JSON.parse((evt as MessageEvent).data) as SyncEventPayload
        if (typeof payload.revision === 'number') {
          setSyncRevision(payload.revision)
          lastRevRef.current = payload.revision
        }
        void refreshWorkspace(true)
        if (['upload', 'rule', 'kb', 'settings', 'workspace', 'review'].includes(payload.kind)) {
          pushToast({
            title: `Workspace synced · rev v${payload.revision}`,
            description: payload.summary,
            variant: 'info',
          })
        }
      } catch {
        void refreshWorkspace(true)
      }
    })

    es.onopen = () => setLiveSynced(true)
    es.onerror = () => setLiveSynced(false)

    return () => {
      es.close()
      setLiveSynced(false)
    }
  }, [currentUser, refreshWorkspace, pushToast])

  const logout = useCallback(async () => {
    try {
      await api.logout()
    } finally {
      clearWorkspaceState()
      await refreshAuth()
    }
  }, [clearWorkspaceState, refreshAuth])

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
      authStatus,
      currentUser,
      isAdmin,
      loadingAuth,
      refreshAuth,
      logout,
      selectedDocId,
      setSelectedDocId,
      documents,
      kb,
      askableSummary,
      history,
      settings,
      evalResults,
      extractionReports,
      activity,
      loadingWorkspace,
      workspaceError,
      syncRevision,
      liveSynced,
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
      authStatus,
      currentUser,
      isAdmin,
      loadingAuth,
      refreshAuth,
      logout,
      selectedDocId,
      documents,
      kb,
      askableSummary,
      history,
      settings,
      evalResults,
      extractionReports,
      activity,
      loadingWorkspace,
      workspaceError,
      syncRevision,
      liveSynced,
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
