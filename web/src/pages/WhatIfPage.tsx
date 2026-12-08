import { ArrowLeftRight, Columns, FlaskConical, Play } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { api } from '../api/client'
import { ProofTreeView } from '../components/ProofTreeView'
import { ThresholdBar } from '../components/ui/DataDisplay'
import { EmptyState, Skeleton } from '../components/ui/Overlays'
import {
  Badge,
  Button,
  Card,
  SegmentedControl,
  Select,
  Slider,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
  Toggle,
} from '../components/ui/Primitives'
import { useClausio } from '../context/ClausioContext'
import type { RequirementResult, WhatIfResponse } from '../types/clausio'

type ScenarioState = Record<string, number | boolean | string>

export function WhatIfPage() {
  const { kb, askableSummary, documents, loadingWorkspace, workspaceError, refreshWorkspace, openSourceViewer, pushToast } = useClausio()
  const [goalPred, setGoalPred] = useState('')
  const [targetOutcome, setTargetOutcome] = useState('yes')
  const [scenario, setScenario] = useState<ScenarioState>({})
  const [pinnedA, setPinnedA] = useState<{ state: ScenarioState; res: WhatIfResponse } | null>(null)
  const [compareMode, setCompareMode] = useState(false)
  const [result, setResult] = useState<WhatIfResponse | null>(null)
  const [running, setRunning] = useState(false)

  // Requirement solver state
  const [reqTarget, setReqTarget] = useState('')
  const [reqMinDom, setReqMinDom] = useState(0)
  const [reqMaxDom, setReqMaxDom] = useState(100)
  const [reqRes, setReqRes] = useState<RequirementResult | null>(null)

  const goalOptions = useMemo(() => {
    const preds = Array.from(
      new Set(kb?.rules.map((r) => r.head.predicate) ?? askableSummary?.active_goal_predicates ?? []),
    )
    return preds.map((p) => ({ value: p, label: p }))
  }, [kb, askableSummary])

  // Auto-generate controls strictly from loaded KB / extracted askable concepts (zero hardcoded defaults)
  const askableControls = useMemo(() => {
    return (kb?.concepts ?? askableSummary?.askable_concepts ?? [])
      .filter((c) => c.askable)
      .slice(0, 12)
  }, [kb, askableSummary])

  const numericAskable = useMemo(
    () =>
      askableControls
        .filter((c) => ['numeric', 'currency', 'duration'].includes(c.value_type))
        .map((c) => ({ value: c.predicate || c.id, label: `${c.label} (${c.unit || 'num'})` })),
    [askableControls],
  )

  useEffect(() => {
    if (goalOptions.length > 0 && (!goalPred || !goalOptions.some((o) => o.value === goalPred))) {
      setGoalPred(goalOptions[0].value)
    }
  }, [goalOptions, goalPred])

  useEffect(() => {
    if (numericAskable.length > 0 && (!reqTarget || !numericAskable.some((o) => o.value === reqTarget))) {
      setReqTarget(numericAskable[0].value)
    }
  }, [numericAskable, reqTarget])

  useEffect(() => {
    if (askableControls.length === 0) return
    setScenario((prev) => {
      if (Object.keys(prev).length > 0) return prev
      const init: ScenarioState = {}
      for (const c of askableControls) {
        const key = c.predicate || c.id
        init[key] = c.value_type === 'boolean' ? false : 0
      }
      return init
    })
  }, [askableControls])

  const buildPayloadFacts = (st: ScenarioState) =>
    Object.entries(st)
      .filter(([pred]) => {
        const concept = askableControls.find((c) => (c.predicate || c.id) === pred)
        if (!concept && pred !== 'student') return false
        return true
      })
      .map(([predicate, value]) => ({
        predicate,
        subject: 'me',
        value,
        unit: askableControls.find((c) => (c.predicate || c.id) === predicate)?.unit || undefined,
      }))

  const runSimulation = async () => {
    setRunning(true)
    try {
      const res = await api.whatIf({
        goal_predicate: goalPred,
        subject: 'me',
        target_outcome: targetOutcome,
        scenario_facts: buildPayloadFacts(scenario),
        compute_counterfactual: true,
      })
      setResult(res)
    } catch (e) {
      pushToast({
        title: 'Simulation failed',
        description: e instanceof Error ? e.message : 'Error',
        variant: 'danger',
      })
    } finally {
      setRunning(false)
    }
  }

  useEffect(() => {
    if ((kb || askableSummary) && documents.length > 0 && goalPred) void runSimulation()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [kb, askableSummary, documents.length, goalPred])

  if (loadingWorkspace && documents.length === 0) {
    return <Skeleton className="h-72" />
  }

  if (workspaceError && documents.length === 0) {
    return (
      <EmptyState
        icon={<FlaskConical className="h-5 w-5" />}
        title="Workspace sync error"
        description={workspaceError}
        action={
          <Button variant="secondary" onClick={() => void refreshWorkspace()}>
            Retry Sync
          </Button>
        }
      />
    )
  }

  if (documents.length === 0 || goalOptions.length === 0) {
    return (
      <EmptyState
        icon={<FlaskConical className="h-5 w-5" />}
        title="No active simulation rules loaded"
        description="Upload a document containing conditional rules or constraints to run What-If scenarios and counterfactual queries."
      />
    )
  }

  const runRequirement = async () => {
    try {
      const res = await api.requirement({
        goal_predicate: goalPred,
        target_predicate: reqTarget,
        expected_outcome: targetOutcome,
        domain_min: reqMinDom,
        domain_max: reqMaxDom,
        scenario_facts: buildPayloadFacts(scenario),
      })
      setReqRes(res)
    } catch (e) {
      pushToast({
        title: 'Requirement solver failed',
        description: e instanceof Error ? e.message : 'Error',
        variant: 'danger',
      })
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold tracking-[-0.02em] text-[var(--text-1)]">
            What-If Simulator &amp; Requirement Solver
          </h1>
          <p className="text-[12px] text-[var(--text-3)]">
            Controls generated dynamically from ontology `askable` concepts with minimal counterfactual flips.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button
            size="sm"
            variant={compareMode ? 'primary' : 'secondary'}
            onClick={() => {
              if (!pinnedA && result) setPinnedA({ state: { ...scenario }, res: result })
              setCompareMode((v) => !v)
            }}
          >
            <Columns className="h-3.5 w-3.5" /> {compareMode ? 'Exit Compare' : 'Pin & Compare'}
          </Button>
          <Button variant="primary" size="sm" loading={running} onClick={runSimulation}>
            <Play className="h-3.5 w-3.5" /> Run Simulation
          </Button>
        </div>
      </div>

      <Tabs defaultValue="scenario">
        <TabsList>
          <TabsTrigger value="scenario">Scenario &amp; Counterfactual</TabsTrigger>
          <TabsTrigger value="requirement">Requirement Solver</TabsTrigger>
        </TabsList>

        <TabsContent value="scenario" className="mt-4">
          <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
            {/* Left Auto-Generated Controls */}
            <Card className="space-y-4 lg:col-span-5">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-[11px] text-[var(--text-3)]">Goal Predicate</label>
                  <Select
                    value={goalPred}
                    onValueChange={setGoalPred}
                    options={goalOptions}
                    className="mt-1 w-full"
                  />
                </div>
                <div>
                  <label className="text-[11px] text-[var(--text-3)]">Desired Outcome</label>
                  <div className="mt-1">
                    <SegmentedControl
                      value={targetOutcome}
                      onChange={setTargetOutcome}
                      ariaLabel="Target outcome"
                      options={[
                        { value: 'yes', label: 'yes' },
                        { value: 'no', label: 'no' },
                      ]}
                    />
                  </div>
                </div>
              </div>

              <div className="space-y-3 border-t border-[var(--border)] pt-3">
                <div className="text-[12px] font-semibold text-[var(--text-2)]">
                  Askable Ontology Inputs ({askableControls.length})
                </div>

                {askableControls.map((c) => {
                  const pred = c.predicate || c.id
                  const val = scenario[pred]
                  if (c.value_type === 'boolean' || c.value_type === 'entity') {
                    const checked = Boolean(val)
                    return (
                      <div
                        key={c.id}
                        className="flex items-center justify-between rounded-[10px] border border-[var(--border)] bg-[var(--surface-2)] px-3 py-2"
                      >
                        <span className="text-[12px] text-[var(--text-1)]">{c.label}</span>
                        <Toggle
                          checked={checked}
                          onCheckedChange={(b) => setScenario((prev) => ({ ...prev, [pred]: b }))}
                          ariaLabel={c.label}
                        />
                      </div>
                    )
                  }

                  if (c.value_type === 'enum') {
                    return (
                      <div
                        key={c.id}
                        className="flex items-center justify-between rounded-[10px] border border-[var(--border)] bg-[var(--surface-2)] px-3 py-2"
                      >
                        <span className="text-[12px] text-[var(--text-1)]">{c.label}</span>
                        <Select
                          value={String(val || 'minor')}
                          onValueChange={(v) => setScenario((prev) => ({ ...prev, [pred]: v }))}
                          options={[
                            { value: 'minor', label: 'minor' },
                            { value: 'major', label: 'major' },
                            { value: 'severe', label: 'severe' },
                          ]}
                        />
                      </div>
                    )
                  }

                  const numVal = typeof val === 'number' ? val : 0
                  const max =
                    c.unit === 'INR'
                      ? 1200000
                      : c.unit === 'cgpa'
                        ? 10
                        : c.unit === 'marks'
                          ? 100
                          : 100
                  const step = c.unit === 'cgpa' ? 0.1 : c.unit === 'INR' ? 25000 : 1
                  return (
                    <div
                      key={c.id}
                      className="rounded-[10px] border border-[var(--border)] bg-[var(--surface-2)] px-3 py-2.5"
                    >
                      <div className="mb-1.5 flex items-center justify-between text-[12px]">
                        <span className="text-[var(--text-1)]">{c.label}</span>
                        <span className="font-mono tabular-nums text-[var(--accent)]">
                          {numVal.toLocaleString()} {c.unit || ''}
                        </span>
                      </div>
                      <Slider
                        value={numVal}
                        min={0}
                        max={max}
                        step={step}
                        ariaLabel={c.label}
                        onValueChange={(n) => setScenario((prev) => ({ ...prev, [pred]: n }))}
                      />
                    </div>
                  )
                })}
              </div>
            </Card>

            {/* Right Outcome + Counterfactual + Optional Comparison */}
            <div className="space-y-4 lg:col-span-7">
              {!result ? (
                <Skeleton className="h-64" />
              ) : (
                <>
                  <Card className="space-y-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <FlaskConical className="h-4 w-4 text-[var(--accent)]" />
                        <h2 className="text-[15px] font-semibold text-[var(--text-1)]">
                          Simulation Verdict
                        </h2>
                      </div>
                      <Badge
                        tone={
                          result.answer === 'true'
                            ? 'success'
                            : result.answer === 'conflict'
                              ? 'warning'
                              : 'danger'
                        }
                        mono
                      >
                        answer: {result.answer}
                      </Badge>
                    </div>

                    {result.solutions.length > 0 && (
                      <div className="flex flex-wrap gap-2">
                        {result.solutions.map((s, idx) => (
                          <Badge key={idx} tone="accent" mono>
                            {Object.entries(s)
                              .map(([k, v]) => `${k} = ${v}`)
                              .join(', ')}
                          </Badge>
                        ))}
                      </div>
                    )}

                    {result.defeated.length > 0 && (
                      <div className="rounded-[10px] border border-[var(--warning)]/30 bg-[var(--warning-soft)] p-3 text-[12px] text-[var(--warning)]">
                        Exceptions / Defeated: {result.defeated.join('; ')}
                      </div>
                    )}

                    <ProofTreeView proofs={result.proofs} />
                  </Card>

                  {/* Smallest change to flip the result */}
                  {result.counterfactual && (
                    <Card className="space-y-2.5 border-[var(--accent)]/30">
                      <div className="flex items-center justify-between">
                        <div className="flex items-center gap-2 text-[13px] font-semibold text-[var(--accent)]">
                          <ArrowLeftRight className="h-4 w-4" /> Smallest Change to Flip Result
                        </div>
                        <Badge tone="neutral" mono>
                          distance: {result.counterfactual.distance}
                        </Badge>
                      </div>
                      {result.counterfactual.changes.length === 0 ? (
                        <p className="text-[12px] text-[var(--text-2)]">
                          No single minimal numeric/boolean flip needed (target outcome already matches or requires additional predicate).
                        </p>
                      ) : (
                        <ul className="space-y-1.5">
                          {result.counterfactual.changes.map((ch, idx) => (
                            <li
                              key={idx}
                              className="flex items-center justify-between rounded-[10px] border border-[var(--border)] bg-[var(--surface-2)] px-3 py-2 font-mono text-[12px]"
                            >
                              <span className="text-[var(--text-1)]">{ch.predicate}</span>
                              <span className="text-[var(--accent)]">
                                {ch.old_value} → {ch.new_value}
                                {ch.delta !== null && ch.delta !== undefined
                                  ? ` (Δ ${ch.delta > 0 ? '+' : ''}${ch.delta})`
                                  : ''}
                              </span>
                            </li>
                          ))}
                        </ul>
                      )}
                    </Card>
                  )}

                  {compareMode && pinnedA && (
                    <Card className="space-y-3">
                      <h3 className="text-[14px] font-semibold">Scenario A vs Current</h3>
                      <div className="grid grid-cols-1 gap-3 md:grid-cols-2 text-[12px]">
                        <div className="rounded-[10px] border border-[var(--border)] bg-[var(--surface-2)] p-3">
                          <div className="font-mono font-semibold text-[var(--info)]">
                            Pinned Scenario A ({pinnedA.res.answer})
                          </div>
                          <pre className="mt-1 font-mono text-[11px] text-[var(--text-2)]">
                            {JSON.stringify(pinnedA.res.solutions)}
                          </pre>
                        </div>
                        <div className="rounded-[10px] border border-[var(--border)] bg-[var(--surface-2)] p-3">
                          <div className="font-mono font-semibold text-[var(--accent)]">
                            Current Scenario ({result.answer})
                          </div>
                          <pre className="mt-1 font-mono text-[11px] text-[var(--text-2)]">
                            {JSON.stringify(result.solutions)}
                          </pre>
                        </div>
                      </div>
                      <div className="space-y-1 text-[11px] font-mono">
                        {Object.keys(scenario)
                          .filter((k) => pinnedA.state[k] !== scenario[k])
                          .map((k) => (
                            <div key={k} className="text-[var(--warning)]">
                              diff {k}: {String(pinnedA.state[k])} → {String(scenario[k])}
                            </div>
                          ))}
                      </div>
                    </Card>
                  )}
                </>
              )}
            </div>
          </div>
        </TabsContent>

        <TabsContent value="requirement" className="mt-4">
          <Card className="space-y-4">
            <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
              <div>
                <label className="text-[11px] text-[var(--text-3)]">Goal Predicate</label>
                <Select value={goalPred} onValueChange={setGoalPred} options={goalOptions} className="mt-1 w-full" />
              </div>
              <div>
                <label className="text-[11px] text-[var(--text-3)]">Target Variable</label>
                <Select
                  value={reqTarget}
                  onValueChange={setReqTarget}
                  options={numericAskable.length > 0 ? numericAskable : [{ value: 'attendance', label: 'Attendance' }]}
                  className="mt-1 w-full"
                />
              </div>
              <div>
                <label className="text-[11px] text-[var(--text-3)]">Domain Range</label>
                <div className="mt-1 flex gap-2">
                  <input
                    type="number"
                    value={reqMinDom}
                    onChange={(e) => setReqMinDom(Number(e.target.value))}
                    className="h-9 w-20 rounded-[8px] border border-[var(--border)] bg-[var(--surface-2)] px-2 font-mono text-[12px]"
                  />
                  <input
                    type="number"
                    value={reqMaxDom}
                    onChange={(e) => setReqMaxDom(Number(e.target.value))}
                    className="h-9 w-24 rounded-[8px] border border-[var(--border)] bg-[var(--surface-2)] px-2 font-mono text-[12px]"
                  />
                </div>
              </div>
              <div className="flex items-end">
                <Button variant="primary" className="w-full" onClick={runRequirement}>
                  Solve Bounds
                </Button>
              </div>
            </div>

            {reqRes && (
              <div className="space-y-4 border-t border-[var(--border)] pt-4">
                <ThresholdBar
                  domainMin={reqMinDom}
                  domainMax={reqMaxDom}
                  feasibleMin={reqRes.min_value}
                  feasibleMax={reqRes.max_value}
                  label={`Solved requirement for ${reqRes.target_predicate}`}
                />
                {reqRes.binding_constraints.length > 0 && (
                  <ul className="space-y-1 font-mono text-[12px] text-[var(--text-2)]">
                    {reqRes.binding_constraints.map((bc, idx) => (
                      <li key={idx}>• {bc}</li>
                    ))}
                  </ul>
                )}
                {reqRes.supporting_clauses.length > 0 && (
                  <div className="flex flex-wrap gap-2">
                    {reqRes.supporting_clauses.map((sc, i) => (
                      <button
                        key={i}
                        type="button"
                        onClick={() => openSourceViewer(sc)}
                        className="rounded-[8px] border border-[var(--border)] bg-[var(--surface-2)] px-2.5 py-1 font-mono text-[11px] text-[var(--accent)] cursor-pointer"
                      >
                        {sc.doc_id} · Cl. {sc.clause_id} (p.{sc.page})
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}
          </Card>
        </TabsContent>
      </Tabs>
    </div>
  )
}
