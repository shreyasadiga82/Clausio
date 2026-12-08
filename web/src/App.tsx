import { AnimatePresence, MotionConfig, motion } from 'framer-motion'
import { useCallback, useEffect, useState } from 'react'
import { AppShell } from './components/AppShell'
import { CommandPalette, type RouteKey } from './components/CommandPalette'
import { Skeleton } from './components/ui/Overlays'
import { ClausioProvider, useClausio } from './context/ClausioContext'
import { AccountPage } from './pages/AccountPage'
import { AdminUsersPage } from './pages/AdminUsersPage'
import { AskPage } from './pages/AskPage'
import { AuthPage } from './pages/AuthPage'
import { ConsistencyPage } from './pages/ConsistencyPage'
import { EvalDashboardPage } from './pages/EvalDashboardPage'
import { HomePage } from './pages/HomePage'
import { KBExplorerPage } from './pages/KBExplorerPage'
import { RuleStudioPage } from './pages/RuleStudioPage'
import { SettingsPage } from './pages/SettingsPage'
import { StyleGuidePage } from './pages/StyleGuidePage'
import { UploadPage } from './pages/UploadPage'
import { UserHistoryPage } from './pages/UserHistoryPage'
import { WhatIfPage } from './pages/WhatIfPage'

const ADMIN_ONLY_ROUTES: RouteKey[] = [
  'kb',
  'rules',
  'consistency',
  'eval',
  'upload',
  'users',
  'settings',
  'styleguide',
]

const AUTH_ONLY_ROUTES: RouteKey[] = ['account', 'users', 'history']

function pathToRoute(pathname: string): RouteKey {
  const clean = pathname.replace(/^\/+|\/+$/g, '').toLowerCase()
  const valid: RouteKey[] = [
    'home',
    'ask',
    'whatif',
    'history',
    'account',
    'kb',
    'rules',
    'consistency',
    'eval',
    'upload',
    'users',
    'settings',
    'styleguide',
  ]
  if (!clean) return 'home'
  return valid.includes(clean as RouteKey) ? (clean as RouteKey) : 'home'
}

function ClausioRouter() {
  const { currentUser, isAdmin, demoMode, loadingAuth } = useClausio()
  const [route, setRoute] = useState<RouteKey>(() =>
    typeof window !== 'undefined' ? pathToRoute(window.location.pathname) : 'home',
  )
  const [prefillAsk, setPrefillAsk] = useState<string>('')
  const [focusRuleId, setFocusRuleId] = useState<string | null>(null)

  const navigate = useCallback(
    (next: RouteKey) => {
      const blockedByAuth = demoMode && AUTH_ONLY_ROUTES.includes(next)
      const blockedByRole = !isAdmin && ADMIN_ONLY_ROUTES.includes(next)
      const guarded = blockedByAuth || blockedByRole ? 'home' : next
      setRoute(guarded)
      const targetPath = guarded === 'home' ? '/' : `/${guarded}`
      if (window.location.pathname !== targetPath) {
        window.history.pushState({}, '', targetPath)
      }
    },
    [demoMode, isAdmin],
  )

  useEffect(() => {
    const onPop = () => setRoute(pathToRoute(window.location.pathname))
    window.addEventListener('popstate', onPop)
    return () => window.removeEventListener('popstate', onPop)
  }, [])

  // Enforce strict role separation and demo-mode route guards on URL changes
  useEffect(() => {
    if (demoMode && AUTH_ONLY_ROUTES.includes(route)) {
      navigate('home')
      return
    }
    if (currentUser && !isAdmin && ADMIN_ONLY_ROUTES.includes(route)) {
      navigate('home')
    }
  }, [currentUser, demoMode, isAdmin, route, navigate])

  const handleHeroAsk = useCallback(
    (q: string) => {
      setPrefillAsk(q)
      navigate('ask')
    },
    [navigate],
  )

  if (loadingAuth) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[var(--bg)] p-6">
        <div className="w-full max-w-md space-y-3">
          <Skeleton className="h-12" />
          <Skeleton className="h-64" />
        </div>
      </div>
    )
  }

  if (!demoMode && !currentUser) {
    return <AuthPage />
  }

  const effectiveRoute: RouteKey =
    (demoMode && AUTH_ONLY_ROUTES.includes(route)) || (!isAdmin && ADMIN_ONLY_ROUTES.includes(route))
      ? 'home'
      : route

  return (
    <AppShell route={effectiveRoute} onNavigate={navigate}>
      <CommandPalette
        onNavigate={navigate}
        onOpenRule={(rid) => setFocusRuleId(rid)}
        onPrefillAsk={(q) => setPrefillAsk(q)}
      />

      <AnimatePresence mode="wait">
        <motion.div
          key={effectiveRoute}
          initial={{ opacity: 0, y: 12, scale: 0.992 }}
          animate={{ opacity: 1, y: 0, scale: 1 }}
          exit={{ opacity: 0, y: -6, scale: 0.996 }}
          transition={{ duration: 0.22, ease: [0.22, 1, 0.36, 1] }}
        >
          {effectiveRoute === 'home' && (
            <HomePage onNavigate={navigate} onAskQuestion={handleHeroAsk} />
          )}
          {effectiveRoute === 'ask' && (
            <AskPage
              prefillQuestion={prefillAsk}
              onClearPrefill={() => setPrefillAsk('')}
              onNavigate={navigate}
            />
          )}
          {effectiveRoute === 'whatif' && <WhatIfPage />}
          {!demoMode && effectiveRoute === 'history' && (
            <UserHistoryPage onAskQuestion={handleHeroAsk} onNavigate={navigate} />
          )}
          {!demoMode && effectiveRoute === 'account' && <AccountPage />}
          {isAdmin && effectiveRoute === 'kb' && <KBExplorerPage />}
          {isAdmin && effectiveRoute === 'rules' && <RuleStudioPage initialRuleId={focusRuleId} />}
          {isAdmin && effectiveRoute === 'consistency' && (
            <ConsistencyPage onOpenRule={(rid) => setFocusRuleId(rid)} onNavigate={navigate} />
          )}
          {isAdmin && effectiveRoute === 'eval' && <EvalDashboardPage />}
          {isAdmin && effectiveRoute === 'upload' && <UploadPage onNavigate={navigate} />}
          {!demoMode && isAdmin && effectiveRoute === 'users' && <AdminUsersPage />}
          {isAdmin && effectiveRoute === 'settings' && <SettingsPage />}
          {isAdmin && effectiveRoute === 'styleguide' && <StyleGuidePage />}
        </motion.div>
      </AnimatePresence>
    </AppShell>
  )
}

export default function App() {
  return (
    <MotionConfig reducedMotion="user">
      <ClausioProvider>
        <ClausioRouter />
      </ClausioProvider>
    </MotionConfig>
  )
}
