import { AnimatePresence, MotionConfig, motion } from 'framer-motion'
import { useCallback, useEffect, useState } from 'react'
import { AppShell } from './components/AppShell'
import { CommandPalette, type RouteKey } from './components/CommandPalette'
import { ClausioProvider } from './context/ClausioContext'
import { AskPage } from './pages/AskPage'
import { ConsistencyPage } from './pages/ConsistencyPage'
import { EvalDashboardPage } from './pages/EvalDashboardPage'
import { HomePage } from './pages/HomePage'
import { KBExplorerPage } from './pages/KBExplorerPage'
import { RuleStudioPage } from './pages/RuleStudioPage'
import { SettingsPage } from './pages/SettingsPage'
import { StyleGuidePage } from './pages/StyleGuidePage'
import { UploadPage } from './pages/UploadPage'
import { WhatIfPage } from './pages/WhatIfPage'

function pathToRoute(pathname: string): RouteKey {
  const clean = pathname.replace(/^\/+|\/+$/g, '').toLowerCase()
  const valid: RouteKey[] = [
    'home',
    'ask',
    'kb',
    'rules',
    'whatif',
    'consistency',
    'eval',
    'upload',
    'settings',
    'styleguide',
  ]
  if (!clean) return 'home'
  return valid.includes(clean as RouteKey) ? (clean as RouteKey) : 'home'
}

function ClausioRouter() {
  const [route, setRoute] = useState<RouteKey>(() =>
    typeof window !== 'undefined' ? pathToRoute(window.location.pathname) : 'home',
  )
  const [prefillAsk, setPrefillAsk] = useState<string>('')
  const [focusRuleId, setFocusRuleId] = useState<string | null>(null)

  const navigate = useCallback((next: RouteKey) => {
    setRoute(next)
    const targetPath = next === 'home' ? '/' : `/${next}`
    if (window.location.pathname !== targetPath) {
      window.history.pushState({}, '', targetPath)
    }
  }, [])

  useEffect(() => {
    const onPop = () => setRoute(pathToRoute(window.location.pathname))
    window.addEventListener('popstate', onPop)
    return () => window.removeEventListener('popstate', onPop)
  }, [])

  const handleHeroAsk = useCallback(
    (q: string) => {
      setPrefillAsk(q)
      navigate('ask')
    },
    [navigate],
  )

  return (
    <AppShell route={route} onNavigate={navigate}>
      <CommandPalette
        onNavigate={navigate}
        onOpenRule={(rid) => setFocusRuleId(rid)}
        onPrefillAsk={(q) => setPrefillAsk(q)}
      />

      <AnimatePresence mode="wait">
        <motion.div
          key={route}
          initial={{ opacity: 0, y: 8 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -4 }}
          transition={{ duration: 0.18, ease: [0.22, 1, 0.36, 1] }}
        >
          {route === 'home' && (
            <HomePage onNavigate={navigate} onAskQuestion={handleHeroAsk} />
          )}
          {route === 'ask' && (
            <AskPage
              prefillQuestion={prefillAsk}
              onClearPrefill={() => setPrefillAsk('')}
              onNavigate={navigate}
            />
          )}
          {route === 'kb' && <KBExplorerPage />}
          {route === 'rules' && <RuleStudioPage initialRuleId={focusRuleId} />}
          {route === 'whatif' && <WhatIfPage />}
          {route === 'consistency' && (
            <ConsistencyPage onOpenRule={(rid) => setFocusRuleId(rid)} onNavigate={navigate} />
          )}
          {route === 'eval' && <EvalDashboardPage />}
          {route === 'upload' && <UploadPage onNavigate={navigate} />}
          {route === 'settings' && <SettingsPage />}
          {route === 'styleguide' && <StyleGuidePage />}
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
