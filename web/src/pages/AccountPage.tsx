import { CheckCircle2, KeyRound, Mail, ShieldCheck } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { api } from '../api/client'
import { Badge, Button, Card, Input, SegmentedControl } from '../components/ui/Primitives'
import { useClausio, type DensityMode, type ThemeMode } from '../context/ClausioContext'

export function AccountPage() {
  const {
    currentUser,
    authStatus,
    refreshAuth,
    theme,
    setTheme,
    density,
    setDensity,
    syncRevision,
    liveSynced,
    pushToast,
  } = useClausio()

  const [verifyOtp, setVerifyOtp] = useState('')
  const [verifySent, setVerifySent] = useState(false)
  const [resetOtp, setResetOtp] = useState('')
  const [resetSent, setResetSent] = useState(false)
  const [newPassword, setNewPassword] = useState('')
  const [busy, setBusy] = useState(false)

  if (!currentUser) return null

  const smtpReady = Boolean(authStatus?.providers.smtp_configured)

  const sendVerifyCode = async () => {
    setBusy(true)
    try {
      await api.requestOtp(currentUser.email, 'verify')
      setVerifySent(true)
      pushToast({ title: `Verification OTP sent to ${currentUser.email}`, variant: 'info' })
    } catch (err) {
      pushToast({
        title: 'Unable to send OTP',
        description: err instanceof Error ? err.message : 'Error',
        variant: 'danger',
      })
    } finally {
      setBusy(false)
    }
  }

  const submitVerifyCode = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    try {
      await api.verifyOtp(currentUser.email, verifyOtp.trim(), 'verify')
      pushToast({ title: 'Email address verified', variant: 'success' })
      setVerifyOtp('')
      await refreshAuth()
    } catch (err) {
      pushToast({
        title: 'Verification failed',
        description: err instanceof Error ? err.message : 'Error',
        variant: 'danger',
      })
    } finally {
      setBusy(false)
    }
  }

  const sendResetCode = async () => {
    setBusy(true)
    try {
      await api.requestOtp(currentUser.email, 'reset')
      setResetSent(true)
      pushToast({ title: `Password reset OTP sent to ${currentUser.email}`, variant: 'info' })
    } catch (err) {
      pushToast({
        title: 'Unable to send OTP',
        description: err instanceof Error ? err.message : 'Error',
        variant: 'danger',
      })
    } finally {
      setBusy(false)
    }
  }

  const submitPasswordReset = async (e: FormEvent) => {
    e.preventDefault()
    if (newPassword.length < 8) {
      pushToast({ title: 'Password must be at least 8 characters', variant: 'warning' })
      return
    }
    setBusy(true)
    try {
      await api.resetPassword(currentUser.email, resetOtp.trim(), newPassword)
      pushToast({ title: 'Password updated cleanly', variant: 'success' })
      setResetOtp('')
      setNewPassword('')
      setResetSent(false)
    } catch (err) {
      pushToast({
        title: 'Password update failed',
        description: err instanceof Error ? err.message : 'Error',
        variant: 'danger',
      })
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="mx-auto max-w-3xl space-y-5">
      <div>
        <h1 className="text-[20px] font-semibold tracking-[-0.02em] text-[var(--text-1)]">
          Account &amp; Security
        </h1>
        <p className="text-[12px] text-[var(--text-3)]">
          Manage your verified identity, linked sign-in providers, password security, and visual preferences.
        </p>
      </div>

      {/* Identity Card */}
      <Card className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="flex h-11 w-11 items-center justify-center rounded-[12px] border border-[var(--border)] bg-[var(--accent-soft)] text-[var(--accent)]">
              <ShieldCheck className="h-5 w-5" />
            </div>
            <div>
              <div className="text-[15px] font-semibold text-[var(--text-1)]">
                {currentUser.name}
              </div>
              <div className="font-mono text-[12px] text-[var(--text-3)]">{currentUser.email}</div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={currentUser.role === 'admin' ? 'accent' : 'info'}>
              Role: {currentUser.role}
            </Badge>
            <Badge tone={currentUser.email_verified ? 'success' : 'warning'}>
              {currentUser.email_verified ? 'Email Verified' : 'Email Unverified'}
            </Badge>
            <Badge tone={liveSynced ? 'success' : 'warning'} mono>
              SSE rev v{syncRevision}
            </Badge>
          </div>
        </div>

        {!currentUser.email_verified && (
          <form
            onSubmit={submitVerifyCode}
            className="space-y-3 rounded-[12px] border border-[var(--warning)]/30 bg-[var(--warning-soft)] p-3.5"
          >
            <div className="flex flex-wrap items-center justify-between gap-2 text-[12px]">
              <span className="font-medium text-[var(--text-1)]">
                Verify your email address with a 6-digit SMTP OTP
              </span>
              <Button
                type="button"
                size="sm"
                variant="secondary"
                disabled={!smtpReady || busy}
                onClick={() => void sendVerifyCode()}
              >
                <Mail className="h-3.5 w-3.5" />
                {verifySent ? 'Resend Code' : 'Send Verification Code'}
              </Button>
            </div>
            {!smtpReady ? (
              <p className="text-[11px] text-[var(--text-3)]">
                SMTP is not configured on the server `.env` yet. Ask an administrator to configure `SMTP_HOST`.
              </p>
            ) : (
              <div className="flex gap-2">
                <Input
                  maxLength={6}
                  required
                  value={verifyOtp}
                  onChange={(e) => setVerifyOtp(e.target.value)}
                  placeholder="Enter 6-digit code"
                  className="max-w-[200px] font-mono tracking-[0.2em]"
                />
                <Button type="submit" size="md" variant="primary" loading={busy}>
                  <CheckCircle2 className="h-3.5 w-3.5" /> Verify Email
                </Button>
              </div>
            )}
          </form>
        )}
      </Card>

      {/* Password Security via Email OTP */}
      <Card className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-[15px] font-semibold">Password Update (Email OTP Verified)</h2>
            <p className="text-[12px] text-[var(--text-3)]">
              Confirm ownership via a 6-digit email OTP before rotating or setting a local password.
            </p>
          </div>
          <Button
            type="button"
            size="sm"
            variant="secondary"
            disabled={!smtpReady || busy}
            onClick={() => void sendResetCode()}
          >
            <Mail className="h-3.5 w-3.5" />
            {resetSent ? 'Resend OTP' : 'Send Reset OTP'}
          </Button>
        </div>

        {smtpReady ? (
          <form onSubmit={submitPasswordReset} className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <Input
              maxLength={6}
              required
              value={resetOtp}
              onChange={(e) => setResetOtp(e.target.value)}
              placeholder="6-digit OTP"
              className="font-mono tracking-[0.2em]"
            />
            <Input
              type="password"
              required
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              placeholder="New password (min 8 chars)"
            />
            <Button type="submit" variant="primary" loading={busy}>
              <KeyRound className="h-3.5 w-3.5" /> Update Password
            </Button>
          </form>
        ) : (
          <p className="text-[12px] text-[var(--text-3)]">
            Configure SMTP in server `.env` to enable OTP-verified self-service password rotation.
          </p>
        )}
      </Card>

      {/* Display Preferences */}
      <Card className="space-y-4">
        <h2 className="text-[15px] font-semibold">Appearance &amp; Workspace Preferences</h2>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="text-[13px] font-medium">Color Theme</div>
            <div className="text-[12px] text-[var(--text-3)]">
              Designed Dark &amp; Light parity meeting WCAG AA contrast.
            </div>
          </div>
          <SegmentedControl
            value={theme}
            onChange={(v) => setTheme(v as ThemeMode)}
            ariaLabel="Color Theme"
            options={[
              { value: 'dark', label: 'Dark' },
              { value: 'light', label: 'Light' },
            ]}
          />
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--border)] pt-3">
          <div>
            <div className="text-[13px] font-medium">Information Density</div>
            <div className="text-[12px] text-[var(--text-3)]">
              Toggle between spacious and compact inspection spacing.
            </div>
          </div>
          <SegmentedControl
            value={density}
            onChange={(v) => setDensity(v as DensityMode)}
            ariaLabel="Information Density"
            options={[
              { value: 'comfortable', label: 'Comfortable' },
              { value: 'compact', label: 'Compact' },
            ]}
          />
        </div>
      </Card>
    </div>
  )
}
