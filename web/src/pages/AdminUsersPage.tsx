import { CheckCircle2, Mail, Shield, Trash2, UserCheck, Users } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { api } from '../api/client'
import { StaggerGroup, StaggerItem } from '../components/ui/Motion3D'
import { ConfirmDialog, Skeleton } from '../components/ui/Overlays'
import { Badge, Button, Card, MetricCard } from '../components/ui/Primitives'
import { useClausio } from '../context/ClausioContext'
import type { AuthUser, UserRole } from '../types/clausio'

export function AdminUsersPage() {
  const { authStatus, currentUser, pushToast } = useClausio()
  const [users, setUsers] = useState<AuthUser[]>([])
  const [loading, setLoading] = useState(true)
  const [sendingTestMail, setSendingTestMail] = useState(false)
  const [deleteTarget, setDeleteTarget] = useState<AuthUser | null>(null)

  const loadUsers = useCallback(async () => {
    setLoading(true)
    try {
      const list = await api.adminListUsers()
      setUsers(list)
    } catch (err) {
      pushToast({
        title: 'Unable to load users',
        description: err instanceof Error ? err.message : 'Error',
        variant: 'danger',
      })
    } finally {
      setLoading(false)
    }
  }, [pushToast])

  useEffect(() => {
    void loadUsers()
  }, [loadUsers])

  const changeRole = async (u: AuthUser, nextRole: UserRole) => {
    try {
      await api.adminUpdateUserRole(u.id, nextRole)
      pushToast({ title: `${u.email} is now ${nextRole}`, variant: 'success' })
      await loadUsers()
    } catch (err) {
      pushToast({
        title: 'Role update blocked',
        description: err instanceof Error ? err.message : 'Error',
        variant: 'danger',
      })
    }
  }

  const handleDelete = async () => {
    if (!deleteTarget) return
    try {
      await api.adminDeleteUser(deleteTarget.id)
      pushToast({ title: `Removed account ${deleteTarget.email}`, variant: 'info' })
      setDeleteTarget(null)
      await loadUsers()
    } catch (err) {
      pushToast({
        title: 'Delete failed',
        description: err instanceof Error ? err.message : 'Error',
        variant: 'danger',
      })
    }
  }

  const handleTestSmtp = async () => {
    setSendingTestMail(true)
    try {
      const res = await api.adminTestSmtp()
      pushToast({
        title: 'SMTP delivery verified',
        description: `Sent test verification OTP to ${res.recipient}`,
        variant: 'success',
      })
    } catch (err) {
      pushToast({
        title: 'SMTP test failed',
        description: err instanceof Error ? err.message : 'Check SMTP settings in .env',
        variant: 'danger',
      })
    } finally {
      setSendingTestMail(false)
    }
  }

  const providers = authStatus?.providers
  const adminCount = users.filter((u) => u.role === 'admin').length
  const verifiedCount = users.filter((u) => u.email_verified).length
  const oauthCount = users.filter((u) => (u.oauth_providers?.length ?? 0) > 0).length

  if (loading) return <Skeleton className="h-72" />

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold tracking-[-0.02em] text-[var(--text-1)]">
            Users &amp; Role Access Control
          </h1>
          <p className="text-[12px] text-[var(--text-3)]">
            Manage registered User and Admin accounts, OAuth links, and live SMTP OTP delivery.
          </p>
        </div>
        <Button variant="secondary" size="sm" onClick={() => void loadUsers()}>
          Refresh Directory
        </Button>
      </div>

      <StaggerGroup className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <StaggerItem>
          <MetricCard label="Accounts" value={users.length} icon={<Users className="h-4 w-4" />} />
        </StaggerItem>
        <StaggerItem>
          <MetricCard label="Admins" value={adminCount} icon={<Shield className="h-4 w-4" />} />
        </StaggerItem>
        <StaggerItem>
          <MetricCard
            label="Email Verified"
            value={verifiedCount}
            icon={<CheckCircle2 className="h-4 w-4" />}
          />
        </StaggerItem>
        <StaggerItem>
          <MetricCard
            label="OAuth Linked"
            value={oauthCount}
            icon={<UserCheck className="h-4 w-4" />}
          />
        </StaggerItem>
      </StaggerGroup>

      {/* SMTP & OAuth Health Panel */}
      <Card className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-[14px] font-semibold text-[var(--text-1)]">
              Identity Provider &amp; SMTP Health
            </h2>
            <p className="text-[12px] text-[var(--text-3)]">
              Configured securely via environment variables (`.env`). Zero secrets are exposed to browser clients.
            </p>
          </div>
          <Button
            variant="secondary"
            size="sm"
            loading={sendingTestMail}
            disabled={!providers?.smtp_configured}
            onClick={() => void handleTestSmtp()}
          >
            <Mail className="h-3.5 w-3.5" />
            Send Test OTP to Me
          </Button>
        </div>
        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
          <div className="flex items-center justify-between rounded-[10px] border border-[var(--border)] bg-[var(--surface-2)] px-3 py-2 text-[12px]">
            <span>SMTP Mail OTP</span>
            <Badge tone={providers?.smtp_configured ? 'success' : 'warning'}>
              {providers?.smtp_configured ? 'Configured' : 'Not set'}
            </Badge>
          </div>
          <div className="flex items-center justify-between rounded-[10px] border border-[var(--border)] bg-[var(--surface-2)] px-3 py-2 text-[12px]">
            <span>Google OAuth 2.0</span>
            <Badge tone={providers?.google_configured ? 'success' : 'warning'}>
              {providers?.google_configured ? 'Configured' : 'Not set'}
            </Badge>
          </div>
          <div className="flex items-center justify-between rounded-[10px] border border-[var(--border)] bg-[var(--surface-2)] px-3 py-2 text-[12px]">
            <span>GitHub OAuth</span>
            <Badge tone={providers?.github_configured ? 'success' : 'warning'}>
              {providers?.github_configured ? 'Configured' : 'Not set'}
            </Badge>
          </div>
        </div>
      </Card>

      {/* Account Table */}
      <Card className="overflow-x-auto p-0">
        <table className="w-full text-left text-[13px]">
          <thead>
            <tr className="border-b border-[var(--border)] text-[11px] uppercase tracking-wider text-[var(--text-3)]">
              <th className="px-4 py-3 font-medium">User</th>
              <th className="px-4 py-3 font-medium">Role</th>
              <th className="px-4 py-3 font-medium">Email Status</th>
              <th className="px-4 py-3 font-medium">Providers</th>
              <th className="px-4 py-3 font-medium text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--border)]">
            {users.map((u) => {
              const isSelf = u.id === currentUser?.id
              return (
                <tr key={u.id} className="hover:bg-[var(--surface-2)]/50">
                  <td className="px-4 py-3">
                    <div className="font-medium text-[var(--text-1)]">
                      {u.name} {isSelf && <span className="text-[11px] text-[var(--accent)]">(you)</span>}
                    </div>
                    <div className="font-mono text-[11px] text-[var(--text-3)]">{u.email}</div>
                  </td>
                  <td className="px-4 py-3">
                    <Badge tone={u.role === 'admin' ? 'accent' : 'info'}>{u.role}</Badge>
                  </td>
                  <td className="px-4 py-3">
                    <Badge tone={u.email_verified ? 'success' : 'neutral'}>
                      {u.email_verified ? 'Verified' : 'Unverified'}
                    </Badge>
                  </td>
                  <td className="px-4 py-3">
                    <div className="flex flex-wrap gap-1">
                      {(u.oauth_providers ?? []).length === 0 ? (
                        <Badge tone="neutral">password/otp</Badge>
                      ) : (
                        u.oauth_providers!.map((p) => (
                          <Badge key={p} tone="info">
                            {p}
                          </Badge>
                        ))
                      )}
                    </div>
                  </td>
                  <td className="px-4 py-3 text-right">
                    <div className="inline-flex items-center gap-2">
                      {!isSelf && (
                        <>
                          <Button
                            size="sm"
                            variant="secondary"
                            onClick={() =>
                              void changeRole(u, u.role === 'admin' ? 'user' : 'admin')
                            }
                          >
                            {u.role === 'admin' ? 'Demote to User' : 'Promote to Admin'}
                          </Button>
                          <Button
                            size="sm"
                            variant="danger"
                            onClick={() => setDeleteTarget(u)}
                            aria-label={`Delete ${u.email}`}
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </Button>
                        </>
                      )}
                    </div>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </Card>

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(v) => {
          if (!v) setDeleteTarget(null)
        }}
        title={`Delete ${deleteTarget?.email ?? ''}?`}
        message="Removes the user account, linked OAuth records, and their personal QA history permanently."
        confirmLabel="Delete Account"
        onConfirm={() => void handleDelete()}
      />
    </div>
  )
}
