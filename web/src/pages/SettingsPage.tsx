import { AlertTriangle, Download, Mail, RotateCcw, Upload } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api } from '../api/client'
import { ConfirmDialog, Skeleton } from '../components/ui/Overlays'
import { Badge, Button, Card, Input, SegmentedControl, Slider, Toggle } from '../components/ui/Primitives'
import { useClausio, type DensityMode } from '../context/ClausioContext'
import type { AppSettings } from '../types/clausio'

export function SettingsPage() {
  const {
    density,
    setDensity,
    settings,
    authStatus,
    demoMode,
    refreshWorkspace,
    pushToast,
  } = useClausio()

  const [form, setForm] = useState<AppSettings | null>(settings)
  const [saving, setSaving] = useState(false)
  const [confirmReset, setConfirmReset] = useState(false)

  useEffect(() => {
    if (settings) setForm(settings)
  }, [settings])

  const saveSettings = async () => {
    if (!form) return
    setSaving(true)
    try {
      await api.updateSettings(form)
      await refreshWorkspace()
      pushToast({ title: 'Settings saved', variant: 'success' })
    } catch (e) {
      pushToast({
        title: 'Save failed',
        description: e instanceof Error ? e.message : 'Error',
        variant: 'danger',
      })
    } finally {
      setSaving(false)
    }
  }

  const handleExportKB = async () => {
    const snap = await api.exportKB()
    const blob = new Blob([JSON.stringify(snap, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `clausio_kb_v${snap.version}.json`
    a.click()
    URL.revokeObjectURL(url)
    pushToast({ title: 'Exported KB snapshot', variant: 'success' })
  }

  if (!form) return <Skeleton className="h-72" />

  return (
    <div className="mx-auto max-w-3xl space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold tracking-[-0.02em] text-[var(--text-1)]">
            Settings &amp; Workspace Data
          </h1>
          <p className="text-[12px] text-[var(--text-3)]">
            Configure inference confidence thresholds, visual appearance, optional LLM plug-in, and KB snapshots.
          </p>
        </div>
        <Button variant="primary" loading={saving} onClick={saveSettings}>
          Save Settings
        </Button>
      </div>

      {/* Reasoning Thresholds */}
      <Card className="space-y-4">
        <h2 className="text-[15px] font-semibold">Reasoning &amp; Matching Thresholds</h2>
        <div>
          <div className="mb-1 flex justify-between text-[13px]">
            <span className="text-[var(--text-2)]">Abstention Confidence Threshold</span>
            <span className="font-mono text-[var(--accent)]">
              {(form.abstention_threshold * 100).toFixed(0)}%
            </span>
          </div>
          <Slider
            value={Math.round(form.abstention_threshold * 100)}
            min={10}
            max={90}
            step={5}
            ariaLabel="Abstention Confidence Threshold"
            onValueChange={(v) => setForm({ ...form, abstention_threshold: v / 100 })}
          />
        </div>

        <div className="flex items-center justify-between border-t border-[var(--border)] pt-3">
          <div>
            <div className="text-[13px] font-medium">Damerau-Levenshtein Fuzzy Concept Matching</div>
            <div className="text-[12px] text-[var(--text-3)]">
              Tolerates spelling typos cleanly without external NLP.
            </div>
          </div>
          <Toggle
            checked={form.use_fuzzy}
            onCheckedChange={(v) => setForm({ ...form, use_fuzzy: v })}
            ariaLabel="Toggle fuzzy matching"
          />
        </div>

        <div className="flex items-center justify-between border-t border-[var(--border)] pt-3">
          <div>
            <div className="text-[13px] font-medium">Multi-Turn Clarification Prompts</div>
            <div className="text-[12px] text-[var(--text-3)]">
              Ask structured inline follow-ups when key parameters are missing.
            </div>
          </div>
          <Toggle
            checked={form.allow_clarification}
            onCheckedChange={(v) => setForm({ ...form, allow_clarification: v })}
            ariaLabel="Toggle clarifications"
          />
        </div>
      </Card>

      {/* Appearance */}
      <Card className="space-y-4">
        <h2 className="text-[15px] font-semibold">Appearance &amp; Units</h2>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <span className="text-[13px] text-[var(--text-2)]">Layout Density</span>
          <SegmentedControl<DensityMode>
            value={density}
            onChange={setDensity}
            ariaLabel="Density mode"
            options={[
              { value: 'comfortable', label: 'Comfortable' },
              { value: 'compact', label: 'Compact' },
            ]}
          />
        </div>
        <div className="text-[12px] text-[var(--text-3)]">
          Canonical unit formats: currency normalized to <code className="font-mono">INR</code> (1 lakh = 100,000), grades on a <code className="font-mono">0–10 CGPA</code> scale, and dates in ISO / working days.
        </div>
      </Card>

      {/* Optional Isolated Local LLM Plug-In */}
      <Card className="space-y-3 border-[var(--warning)]/30">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 text-[var(--warning)]" />
            <h2 className="text-[15px] font-semibold">Optional Local LLM Rephraser</h2>
          </div>
          <Badge tone={form.llm.enabled ? 'warning' : 'neutral'}>
            {form.llm.enabled ? 'Enabled (Rephrase Only)' : 'OFF by Default'}
          </Badge>
        </div>
        <p className="text-[12px] text-[var(--warning)]">
          Not part of the graded reasoning engine. Core extraction, retrieval, and logical inference operate deterministically with zero LLM calls.
        </p>

        <div className="flex items-center justify-between pt-1">
          <span className="text-[13px]">Enable optional post-answer phrasing</span>
          <Toggle
            checked={form.llm.enabled}
            onCheckedChange={(v) => setForm({ ...form, llm: { ...form.llm, enabled: v } })}
            ariaLabel="Toggle optional LLM rephraser"
          />
        </div>

        {form.llm.enabled && (
          <div className="grid grid-cols-1 gap-3 pt-2 md:grid-cols-2">
            <div>
              <label className="text-[11px] text-[var(--text-3)]">Local OpenAI-Compatible Endpoint</label>
              <Input
                value={form.llm.base_url}
                onChange={(e) =>
                  setForm({ ...form, llm: { ...form.llm, base_url: e.target.value } })
                }
                className="mt-1 font-mono"
              />
            </div>
            <div>
              <label className="text-[11px] text-[var(--text-3)]">Local Model Name</label>
              <Input
                value={form.llm.model}
                onChange={(e) =>
                  setForm({ ...form, llm: { ...form.llm, model: e.target.value } })
                }
                className="mt-1 font-mono"
              />
            </div>
          </div>
        )}
      </Card>

      {/* Auth / SMTP / OAuth Configuration Status (only when CLAUSIO_AUTH=on) */}
      {!demoMode && (
        <Card className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-[15px] font-semibold">Authentication, SMTP OTP &amp; OAuth2</h2>
              <p className="text-[12px] text-[var(--text-3)]">
                Configured server-side via `.env`. Test live SMTP OTP delivery directly to your administrator address.
              </p>
            </div>
            <Button
              variant="secondary"
              size="sm"
              disabled={!authStatus?.providers.smtp_configured}
              onClick={async () => {
                try {
                  const res = await api.adminTestSmtp()
                  pushToast({ title: `Test OTP dispatched to ${res.recipient}`, variant: 'success' })
                } catch (err) {
                  pushToast({
                    title: 'SMTP test failed',
                    description: err instanceof Error ? err.message : 'Error',
                    variant: 'danger',
                  })
                }
              }}
            >
              <Mail className="h-3.5 w-3.5" /> Test SMTP Email
            </Button>
          </div>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-3 text-[12px]">
            <div className="flex items-center justify-between rounded-[8px] border border-[var(--border)] bg-[var(--surface-2)] px-3 py-2">
              <span>SMTP Mail OTP</span>
              <Badge tone={authStatus?.providers.smtp_configured ? 'success' : 'warning'}>
                {authStatus?.providers.smtp_configured ? 'Ready' : 'Not set'}
              </Badge>
            </div>
            <div className="flex items-center justify-between rounded-[8px] border border-[var(--border)] bg-[var(--surface-2)] px-3 py-2">
              <span>Google OAuth 2.0</span>
              <Badge tone={authStatus?.providers.google_configured ? 'success' : 'warning'}>
                {authStatus?.providers.google_configured ? 'Ready' : 'Not set'}
              </Badge>
            </div>
            <div className="flex items-center justify-between rounded-[8px] border border-[var(--border)] bg-[var(--surface-2)] px-3 py-2">
              <span>GitHub OAuth</span>
              <Badge tone={authStatus?.providers.github_configured ? 'success' : 'warning'}>
                {authStatus?.providers.github_configured ? 'Ready' : 'Not set'}
              </Badge>
            </div>
          </div>
        </Card>
      )}

      {/* Data Management */}
      <Card className="space-y-3">
        <h2 className="text-[15px] font-semibold">Knowledge Base Data Management</h2>
        <div className="flex flex-wrap gap-2.5">
          <Button
            variant="secondary"
            size="sm"
            onClick={async () => {
              const res = await api.loadSamples()
              await refreshWorkspace()
              pushToast({
                title: `Loaded ${res.documents} sample documents (${res.rules} rules)`,
                variant: 'success',
              })
            }}
          >
            <Upload className="h-3.5 w-3.5" /> Load Samples
          </Button>
          <Button variant="secondary" size="sm" onClick={handleExportKB}>
            <Download className="h-3.5 w-3.5" /> Export KB JSON
          </Button>
          <label className="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-[10px] border border-[var(--border)] bg-[var(--surface-2)] px-3 text-[12px] font-medium text-[var(--text-1)] hover:border-[var(--border-strong)]">
            <Upload className="h-3.5 w-3.5" /> Import KB JSON
            <input
              type="file"
              accept=".json"
              className="hidden"
              onChange={async (e) => {
                const f = e.target.files?.[0]
                if (!f) return
                try {
                  const text = await f.text()
                  const json = JSON.parse(text) as { facts: unknown[]; rules: unknown[] }
                  await api.importKB(json)
                  await refreshWorkspace()
                  pushToast({ title: 'Imported KB JSON', variant: 'success' })
                } catch (err) {
                  pushToast({
                    title: 'Import failed',
                    description: err instanceof Error ? err.message : 'Invalid JSON',
                    variant: 'danger',
                  })
                }
              }}
            />
          </label>
          <Button variant="danger" size="sm" onClick={() => setConfirmReset(true)}>
            <RotateCcw className="h-3.5 w-3.5" /> Reset Workspace
          </Button>
        </div>
      </Card>

      <ConfirmDialog
        open={confirmReset}
        onOpenChange={setConfirmReset}
        title="Reset Workspace Knowledge Base?"
        message="This clears loaded documents, rules, facts, and active session memory across synced clients. User accounts are preserved."
        confirmLabel="Reset Workspace"
        onConfirm={async () => {
          await api.resetWorkspace()
          await refreshWorkspace()
          pushToast({ title: 'Workspace reset cleanly', variant: 'info' })
        }}
      />
    </div>
  )
}
