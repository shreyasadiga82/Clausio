import { motion } from 'framer-motion'
import { KeyRound, Lock, Mail, ShieldCheck, UserPlus } from 'lucide-react'
import { useEffect, useState, type FormEvent } from 'react'
import { api } from '../api/client'
import { Tilt3DCard } from '../components/ui/Motion3D'
import { Badge, Button, Input, SegmentedControl } from '../components/ui/Primitives'
import { useClausio } from '../context/ClausioContext'

type AuthMode = 'login' | 'otp' | 'register' | 'reset'

export function AuthPage() {
  const { authStatus, refreshAuth, pushToast } = useClausio()
  const bootstrapRequired = Boolean(authStatus?.bootstrap_admin_required)
  const providers = authStatus?.providers

  const [mode, setMode] = useState<AuthMode>('login')
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [otpCode, setOtpCode] = useState('')
  const [otpSent, setOtpSent] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [infoMsg, setInfoMsg] = useState<string | null>(null)

  useEffect(() => {
    const params = new URLSearchParams(window.location.search)
    const oauthErr = params.get('auth_error')
    if (oauthErr) {
      setErrorMsg(`OAuth sign-in failed: ${oauthErr}`)
      window.history.replaceState({}, '', window.location.pathname)
    }
  }, [])

  const handleBootstrap = async (e: FormEvent) => {
    e.preventDefault()
    setErrorMsg(null)
    if (password.length < 8) {
      setErrorMsg('Administrator password must be at least 8 characters.')
      return
    }
    if (password !== confirmPassword) {
      setErrorMsg('Passwords do not match.')
      return
    }
    setSubmitting(true)
    try {
      await api.bootstrapAdmin({ email: email.trim(), name: name.trim(), password })
      pushToast({ title: 'Administrator initialized', variant: 'success' })
      await refreshAuth()
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Initialization failed')
    } finally {
      setSubmitting(false)
    }
  }

  const handlePasswordSubmit = async (e: FormEvent) => {
    e.preventDefault()
    setErrorMsg(null)
    setInfoMsg(null)
    setSubmitting(true)
    try {
      if (mode === 'register') {
        if (password.length < 8) {
          setErrorMsg('Password must be at least 8 characters.')
          setSubmitting(false)
          return
        }
        await api.registerUser({ email: email.trim(), name: name.trim(), password })
        pushToast({ title: 'Account created', variant: 'success' })
      } else {
        await api.loginPassword({ email: email.trim(), password })
        pushToast({ title: 'Signed in', variant: 'success' })
      }
      await refreshAuth()
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Authentication failed')
    } finally {
      setSubmitting(false)
    }
  }

  const handleRequestOtp = async (purpose: 'login' | 'reset') => {
    setErrorMsg(null)
    setInfoMsg(null)
    if (!email.trim()) {
      setErrorMsg('Enter your email address first.')
      return
    }
    setSubmitting(true)
    try {
      await api.requestOtp(email.trim(), purpose)
      setOtpSent(true)
      setInfoMsg(`A 6-digit verification code was sent to ${email.trim()}.`)
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Unable to send OTP email')
    } finally {
      setSubmitting(false)
    }
  }

  const handleVerifyOtpSubmit = async (e: FormEvent) => {
    e.preventDefault()
    setErrorMsg(null)
    setSubmitting(true)
    try {
      if (mode === 'otp') {
        await api.verifyOtp(email.trim(), otpCode.trim(), 'login')
        pushToast({ title: 'Signed in with Email OTP', variant: 'success' })
        await refreshAuth()
      } else if (mode === 'reset') {
        if (password.length < 8) {
          setErrorMsg('New password must be at least 8 characters.')
          setSubmitting(false)
          return
        }
        await api.resetPassword(email.trim(), otpCode.trim(), password)
        setInfoMsg('Password updated. Sign in with your new password.')
        setMode('login')
        setOtpCode('')
        setPassword('')
        setOtpSent(false)
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Verification failed')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="relative flex min-h-screen flex-col items-center justify-center overflow-hidden bg-[var(--bg)] px-4 py-10 text-[var(--text-1)]">
      {/* 3D Perspective Architectural Floor & Soft Teal Spotlight */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-x-0 top-[44%] h-[65vh] opacity-75"
      >
        <div className="grid-floor-3d h-full w-full" />
      </div>
      <div
        aria-hidden="true"
        className="pointer-events-none absolute left-1/2 top-1/3 h-[420px] w-[520px] -translate-x-1/2 -translate-y-1/2 rounded-full opacity-35 blur-3xl"
        style={{ background: 'radial-gradient(circle, rgba(94,234,212,0.18), transparent 70%)' }}
      />

      <motion.div
        initial={{ opacity: 0, y: 16, scale: 0.98 }}
        animate={{ opacity: 1, y: 0, scale: 1 }}
        transition={{ type: 'spring', stiffness: 280, damping: 26 }}
        className="relative z-10 w-full max-w-[440px] space-y-6"
      >
        {/* Floating 3D Brand Header */}
        <div className="flex flex-col items-center text-center">
          <motion.div
            whileHover={{ rotateX: 10, rotateY: -10, scale: 1.06 }}
            transition={{ type: 'spring', stiffness: 320, damping: 20 }}
            className="animate-float-slow mb-3 flex h-13 w-13 items-center justify-center rounded-[15px] border border-[var(--border-strong)] bg-[var(--surface-1)] shadow-[inset_0_1px_0_rgba(255,255,255,0.1),0_14px_30px_rgba(0,0,0,0.65),0_0_24px_rgba(94,234,212,0.14)]"
          >
            <svg viewBox="0 0 28 28" className="h-7 w-7" aria-hidden="true" fill="none">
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
          </motion.div>
          <h1 className="text-[24px] font-semibold tracking-[-0.02em] text-[var(--text-1)]">
            Clausio
          </h1>
          <p className="mt-1 text-[13px] text-[var(--text-3)]">
            {bootstrapRequired
              ? 'First-run setup: initialize the workspace administrator.'
              : 'Explainable Document QA · Sign in to access your synced workspace.'}
          </p>
        </div>

        <Tilt3DCard maxTilt={2.2} liftOnHover={false} className="space-y-5 p-6">
          {errorMsg && (
            <div
              role="alert"
              className="rounded-[10px] border border-[var(--danger)]/40 bg-[var(--danger-soft)] px-3.5 py-2.5 text-[12px] text-[var(--danger)]"
            >
              {errorMsg}
            </div>
          )}
          {infoMsg && (
            <div className="rounded-[10px] border border-[var(--success)]/35 bg-[var(--success-soft)] px-3.5 py-2.5 text-[12px] text-[var(--success)]">
              {infoMsg}
            </div>
          )}

          {bootstrapRequired ? (
            <form onSubmit={handleBootstrap} className="space-y-4">
              <div className="flex items-center justify-between">
                <Badge tone="accent">
                  <ShieldCheck className="h-3 w-3" /> Initial Admin Setup
                </Badge>
                <span className="font-mono text-[11px] text-[var(--text-3)]">Role: admin</span>
              </div>

              <label className="block space-y-1 text-[12px] text-[var(--text-2)]">
                <span>Full Name</span>
                <Input
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Lead Administrator"
                />
              </label>

              <label className="block space-y-1 text-[12px] text-[var(--text-2)]">
                <span>Admin Email</span>
                <Input
                  required
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="admin@organization.org"
                />
              </label>

              <label className="block space-y-1 text-[12px] text-[var(--text-2)]">
                <span>Password (min 8 chars)</span>
                <Input
                  required
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                />
              </label>

              <label className="block space-y-1 text-[12px] text-[var(--text-2)]">
                <span>Confirm Password</span>
                <Input
                  required
                  type="password"
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  placeholder="••••••••"
                />
              </label>

              <Button type="submit" variant="primary" size="lg" loading={submitting} className="w-full">
                Create Administrator Account
              </Button>
            </form>
          ) : (
            <>
              <SegmentedControl
                value={mode}
                ariaLabel="Authentication mode"
                onChange={(v) => {
                  setMode(v as AuthMode)
                  setErrorMsg(null)
                  setInfoMsg(null)
                  setOtpSent(false)
                }}
                options={[
                  { value: 'login', label: 'Sign In' },
                  { value: 'otp', label: 'Email OTP' },
                  { value: 'register', label: 'Register' },
                ]}
              />

              {(mode === 'login' || mode === 'register') && (
                <motion.div
                  key={mode}
                  initial={{ opacity: 0, y: 6 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ duration: 0.14 }}
                >
                <form
                  onSubmit={handlePasswordSubmit}
                  className="space-y-3.5"
                >
                  {mode === 'register' && (
                    <label className="block space-y-1 text-[12px] text-[var(--text-2)]">
                      <span>Full Name</span>
                      <Input
                        required
                        value={name}
                        onChange={(e) => setName(e.target.value)}
                        placeholder="Your name"
                      />
                    </label>
                  )}

                  <label className="block space-y-1 text-[12px] text-[var(--text-2)]">
                    <span>Email Address</span>
                    <Input
                      required
                      type="email"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      placeholder="you@domain.com"
                    />
                  </label>

                  <label className="block space-y-1 text-[12px] text-[var(--text-2)]">
                    <span>Password</span>
                    <Input
                      required
                      type="password"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder={mode === 'register' ? 'At least 8 characters' : '••••••••'}
                    />
                  </label>

                  <Button type="submit" variant="primary" size="lg" loading={submitting} className="w-full">
                    {mode === 'register' ? (
                      <>
                        <UserPlus className="h-4 w-4" /> Create Standard Account
                      </>
                    ) : (
                      <>
                        <Lock className="h-4 w-4" /> Sign In
                      </>
                    )}
                  </Button>

                  {mode === 'login' && (
                    <div className="flex justify-end">
                      <button
                        type="button"
                        onClick={() => {
                          setMode('reset')
                          setErrorMsg(null)
                          setOtpSent(false)
                        }}
                        className="text-[12px] text-[var(--text-3)] hover:text-[var(--accent)] cursor-pointer"
                      >
                        Forgot password? Reset via Email OTP
                      </button>
                    </div>
                  )}
                </form>
                </motion.div>
              )}

              {(mode === 'otp' || mode === 'reset') && (
                <form onSubmit={handleVerifyOtpSubmit} className="space-y-3.5">
                  <div className="flex items-center justify-between text-[12px]">
                    <span className="font-medium text-[var(--text-2)]">
                      {mode === 'otp' ? 'One-Time Passcode Sign-In' : 'Reset Password via Email OTP'}
                    </span>
                    <Badge tone={providers?.smtp_configured ? 'success' : 'warning'}>
                      {providers?.smtp_configured ? 'SMTP Ready' : 'SMTP Unconfigured'}
                    </Badge>
                  </div>

                  <label className="block space-y-1 text-[12px] text-[var(--text-2)]">
                    <span>Account Email</span>
                    <div className="flex gap-2">
                      <Input
                        required
                        type="email"
                        value={email}
                        onChange={(e) => setEmail(e.target.value)}
                        placeholder="you@domain.com"
                      />
                      <Button
                        type="button"
                        variant="secondary"
                        disabled={!providers?.smtp_configured || submitting}
                        onClick={() => void handleRequestOtp(mode === 'otp' ? 'login' : 'reset')}
                      >
                        <Mail className="h-3.5 w-3.5" />
                        {otpSent ? 'Resend' : 'Send Code'}
                      </Button>
                    </div>
                  </label>

                  <label className="block space-y-1 text-[12px] text-[var(--text-2)]">
                    <span>6-Digit Verification Code</span>
                    <Input
                      required
                      maxLength={6}
                      value={otpCode}
                      onChange={(e) => setOtpCode(e.target.value)}
                      placeholder="123456"
                      className="font-mono tracking-[0.25em]"
                    />
                  </label>

                  {mode === 'reset' && (
                    <label className="block space-y-1 text-[12px] text-[var(--text-2)]">
                      <span>New Password (min 8 chars)</span>
                      <Input
                        required
                        type="password"
                        value={password}
                        onChange={(e) => setPassword(e.target.value)}
                        placeholder="••••••••"
                      />
                    </label>
                  )}

                  <Button type="submit" variant="primary" size="lg" loading={submitting} className="w-full">
                    <KeyRound className="h-4 w-4" />
                    {mode === 'otp' ? 'Verify Code & Sign In' : 'Reset Password'}
                  </Button>

                  {mode === 'reset' && (
                    <button
                      type="button"
                      onClick={() => setMode('login')}
                      className="w-full text-center text-[12px] text-[var(--text-3)] hover:text-[var(--text-1)] cursor-pointer"
                    >
                      Back to password sign-in
                    </button>
                  )}
                </form>
              )}

              {/* OAuth Providers */}
              <div className="space-y-3 border-t border-[var(--border)] pt-4">
                <div className="text-center text-[11px] uppercase tracking-wider text-[var(--text-3)]">
                  Single Sign-On Providers
                </div>
                <div className="grid grid-cols-2 gap-2.5">
                  <Button
                    type="button"
                    variant="secondary"
                    disabled={!providers?.google_configured}
                    title={
                      providers?.google_configured
                        ? 'Sign in with Google'
                        : 'Set GOOGLE_CLIENT_ID & GOOGLE_CLIENT_SECRET in .env'
                    }
                    onClick={() => {
                      window.location.href = api.oauthLoginUrl('google')
                    }}
                  >
                    <svg className="h-4 w-4" viewBox="0 0 24 24" aria-hidden="true">
                      <path
                        fill="currentColor"
                        d="M21.35 11.1h-9.17v2.73h6.51c-.33 3.81-3.5 5.44-6.5 5.44C8.36 19.27 5 16.25 5 12c0-4.1 3.2-7.27 7.2-7.27c3.09 0 4.9 1.97 4.9 1.97L19 4.72S16.56 2 12.1 2C6.42 2 2.03 6.8 2.03 12c0 5.05 4.13 10 10.22 10c5.35 0 9.25-3.67 9.25-9.09c0-1.15-.15-1.81-.15-1.81Z"
                      />
                    </svg>
                    Google
                  </Button>

                  <Button
                    type="button"
                    variant="secondary"
                    disabled={!providers?.github_configured}
                    title={
                      providers?.github_configured
                        ? 'Sign in with GitHub'
                        : 'Set GITHUB_CLIENT_ID & GITHUB_CLIENT_SECRET in .env'
                    }
                    onClick={() => {
                      window.location.href = api.oauthLoginUrl('github')
                    }}
                  >
                    <svg className="h-4 w-4" viewBox="0 0 24 24" aria-hidden="true">
                      <path
                        fill="currentColor"
                        d="M12 2A10 10 0 0 0 2 12c0 4.42 2.87 8.17 6.84 9.5c.5.08.66-.23.66-.5v-1.69c-2.77.6-3.36-1.34-3.36-1.34c-.46-1.16-1.11-1.47-1.11-1.47c-.91-.62.07-.6.07-.6c1 .07 1.53 1.03 1.53 1.03c.87 1.52 2.34 1.07 2.91.83c.09-.65.35-1.09.63-1.34c-2.22-.25-4.55-1.11-4.55-4.92c0-1.11.38-2 1.03-2.71c-.1-.25-.45-1.29.1-2.64c0 0 .84-.27 2.75 1.02c.79-.22 1.65-.33 2.5-.33s1.71.11 2.5.33c1.91-1.29 2.75-1.02 2.75-1.02c.55 1.35.2 2.39.1 2.64c.65.71 1.03 1.6 1.03 2.71c0 3.82-2.34 4.66-4.57 4.91c.36.31.69.92.69 1.85V21c0 .27.16.59.67.5C19.14 20.16 22 16.42 22 12A10 10 0 0 0 12 2Z"
                      />
                    </svg>
                    GitHub
                  </Button>
                </div>
              </div>
            </>
          )}
        </Tilt3DCard>
      </motion.div>
    </div>
  )
}
