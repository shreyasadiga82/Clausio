import { useEffect, useState } from 'react'
import { AlertTriangle, Save } from 'lucide-react'
import { api } from '../api/client'
import type { AppSettings } from '../types/clausio'

export function SettingsPage() {
  const [settings, setSettings] = useState<AppSettings | null>(null)
  const [savedMsg, setSavedMsg] = useState('')

  useEffect(() => {
    void api.getSettings().then(setSettings)
  }, [])

  if (!settings) {
    return <p className="text-sm text-slate-400">Loading settings...</p>
  }

  const handleSave = async () => {
    const updated = await api.updateSettings(settings)
    setSettings(updated)
    setSavedMsg('Settings updated.')
  }

  return (
    <div className="max-w-2xl space-y-6">
      <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-4">
        <h2 className="text-sm font-semibold">Core Reasoning & Abstention Settings</h2>

        <label className="block text-xs text-slate-300">
          Abstention Confidence Threshold:{' '}
          <span className="font-mono text-indigo-300">{settings.abstention_threshold.toFixed(2)}</span>
          <input
            type="range"
            min={0}
            max={0.95}
            step={0.05}
            value={settings.abstention_threshold}
            onChange={(e) =>
              setSettings({ ...settings, abstention_threshold: Number(e.target.value) })
            }
            className="mt-1 w-full accent-indigo-500"
          />
        </label>

        <label className="flex items-center gap-2 text-xs text-slate-200 cursor-pointer">
          <input
            type="checkbox"
            checked={settings.use_fuzzy}
            onChange={(e) => setSettings({ ...settings, use_fuzzy: e.target.checked })}
          />
          Enable Damerau-Levenshtein Fuzzy Concept Matching
        </label>

        <label className="flex items-center gap-2 text-xs text-slate-200 cursor-pointer">
          <input
            type="checkbox"
            checked={settings.allow_clarification}
            onChange={(e) => setSettings({ ...settings, allow_clarification: e.target.checked })}
          />
          Ask Clarifying Questions on Ambiguous Inputs
        </label>
      </section>

      <section className="rounded-xl border border-amber-500/30 bg-amber-500/5 p-5 space-y-4">
        <div className="flex items-start gap-2.5 text-amber-300">
          <AlertTriangle className="w-5 h-5 shrink-0 mt-0.5" />
          <div className="text-xs">
            <h2 className="text-sm font-semibold">Optional Local LLM Rephraser (OFF by default)</h2>
            <p className="mt-1 text-amber-200/80">
              Hard guard: The LLM is never used for extraction, retrieval, matching, or reasoning.
              If enabled, it only rephrases finished, already-verified AnswerCards in a separate
              UI box labeled &ldquo;LLM-rephrased (not part of reasoning)&rdquo;.
            </p>
          </div>
        </div>

        <label className="flex items-center gap-2 text-xs text-slate-200 cursor-pointer">
          <input
            type="checkbox"
            checked={settings.llm.enabled}
            onChange={(e) =>
              setSettings({ ...settings, llm: { ...settings.llm, enabled: e.target.checked } })
            }
          />
          Enable Optional Local LLM Post-Answer Rephrasing
        </label>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
          <label className="block text-slate-300">
            Local OpenAI-Compatible Endpoint URL
            <input
              type="text"
              value={settings.llm.base_url}
              onChange={(e) =>
                setSettings({ ...settings, llm: { ...settings.llm, base_url: e.target.value } })
              }
              className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white"
            />
          </label>
          <label className="block text-slate-300">
            Model Name
            <input
              type="text"
              value={settings.llm.model}
              onChange={(e) =>
                setSettings({ ...settings, llm: { ...settings.llm, model: e.target.value } })
              }
              className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white"
            />
          </label>
        </div>
      </section>

      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={() => void handleSave()}
          className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-500"
        >
          <Save className="w-3.5 h-3.5" /> Save Settings
        </button>
        {savedMsg && <span className="text-xs text-emerald-300">{savedMsg}</span>}
      </div>
    </div>
  )
}
