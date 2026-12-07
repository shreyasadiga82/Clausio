import { useEffect, useState } from 'react'
import { Sliders, Calculator, ArrowRightLeft } from 'lucide-react'
import { api } from '../api/client'
import { ProofTreeView } from '../components/ProofTreeView'
import type { Provenance, RequirementResult, WhatIfResponse } from '../types/clausio'

interface Props {
  onNavigateToClause: (docId: string, clauseId: string) => void
}

export function WhatIfPage({ onNavigateToClause }: Props) {
  const [goalPred, setGoalPred] = useState<'exam_eligible' | 'course_passed' | 'scholarship_eligible'>('exam_eligible')
  const [attendance, setAttendance] = useState(70)
  const [medLeave, setMedLeave] = useState(false)
  const [ciaMarks, setCiaMarks] = useState(16)
  const [eseMarks, setEseMarks] = useState(22)
  const [cgpa, setCgpa] = useState(8.5)
  const [backlogs, setBacklogs] = useState(0)
  const [income, setIncome] = useState(400000)

  const [whatIfRes, setWhatIfRes] = useState<WhatIfResponse | null>(null)
  const [reqRes, setReqRes] = useState<RequirementResult | null>(null)

  useEffect(() => {
    const scenarioFacts: { predicate: string; value: number | boolean | string }[] = [
      { predicate: 'student', value: true },
      { predicate: 'attendance', value: attendance },
      { predicate: 'cia_marks', value: ciaMarks },
      { predicate: 'ese_marks', value: eseMarks },
      { predicate: 'cgpa', value: cgpa },
      { predicate: 'active_backlogs', value: backlogs },
      { predicate: 'family_income', value: income },
    ]
    if (medLeave) {
      scenarioFacts.push({ predicate: 'medical_leave_approved', value: true })
    }

    void api
      .whatIf({
        goal_predicate: goalPred,
        target_outcome: 'yes',
        scenario_facts: scenarioFacts,
        compute_counterfactual: true,
      })
      .then(setWhatIfRes)

    void api
      .requirement({
        goal_predicate: 'course_passed',
        target_predicate: 'ese_marks',
        domain_min: 0,
        domain_max: 60,
        scenario_facts: [{ predicate: 'cia_marks', value: ciaMarks }],
      })
      .then(setReqRes)
  }, [goalPred, attendance, medLeave, ciaMarks, eseMarks, cgpa, backlogs, income])

  const jumpSrc = (src: Provenance) => {
    if (src.doc_id && src.clause_id) onNavigateToClause(src.doc_id, src.clause_id)
  }

  return (
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
      <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-4">
        <div className="flex items-center gap-2 text-sm font-semibold">
          <Sliders className="w-4 h-4 text-emerald-400" /> Scenario Parameters
        </div>

        <label className="block text-xs text-slate-300">
          Target Policy Goal
          <select
            value={goalPred}
            onChange={(e) => setGoalPred(e.target.value as typeof goalPred)}
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
          >
            <option value="exam_eligible">End-Semester Exam Eligibility</option>
            <option value="course_passed">Theory Course Pass Status</option>
            <option value="scholarship_eligible">Scholarship Eligibility</option>
          </select>
        </label>

        <label className="block text-xs text-slate-300">
          Attendance: <span className="font-mono text-indigo-300">{attendance}%</span>
          <input
            type="range"
            min={40}
            max={100}
            value={attendance}
            onChange={(e) => setAttendance(Number(e.target.value))}
            className="mt-1 w-full accent-indigo-500"
          />
        </label>

        <label className="inline-flex items-center gap-2 text-xs text-slate-200 cursor-pointer">
          <input type="checkbox" checked={medLeave} onChange={(e) => setMedLeave(e.target.checked)} />
          Medical Leave Approved (Dean)
        </label>

        <label className="block text-xs text-slate-300">
          CIA Marks (out of 40): <span className="font-mono text-indigo-300">{ciaMarks}</span>
          <input
            type="range"
            min={0}
            max={40}
            value={ciaMarks}
            onChange={(e) => setCiaMarks(Number(e.target.value))}
            className="mt-1 w-full accent-indigo-500"
          />
        </label>

        <label className="block text-xs text-slate-300">
          ESE Marks (out of 60): <span className="font-mono text-indigo-300">{eseMarks}</span>
          <input
            type="range"
            min={0}
            max={60}
            value={eseMarks}
            onChange={(e) => setEseMarks(Number(e.target.value))}
            className="mt-1 w-full accent-indigo-500"
          />
        </label>

        <label className="block text-xs text-slate-300">
          CGPA: <span className="font-mono text-indigo-300">{cgpa.toFixed(2)}</span>
          <input
            type="range"
            min={4}
            max={10}
            step={0.1}
            value={cgpa}
            onChange={(e) => setCgpa(Number(e.target.value))}
            className="mt-1 w-full accent-indigo-500"
          />
        </label>

        <div className="grid grid-cols-2 gap-3 text-xs">
          <label className="block text-slate-300">
            Active Backlogs
            <input
              type="number"
              min={0}
              max={10}
              value={backlogs}
              onChange={(e) => setBacklogs(Number(e.target.value))}
              className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-white"
            />
          </label>
          <label className="block text-slate-300">
            Family Income (INR)
            <input
              type="number"
              min={0}
              step={50000}
              value={income}
              onChange={(e) => setIncome(Number(e.target.value))}
              className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-white"
            />
          </label>
        </div>
      </section>

      <div className="lg:col-span-2 space-y-5">
        <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">Live Inference Verdict</h2>
            <span className="rounded-full bg-indigo-500/20 px-3 py-1 text-xs font-semibold text-indigo-200">
              {whatIfRes?.answer ?? 'evaluating...'}
            </span>
          </div>
          {whatIfRes && (
            <>
              <div className="font-mono text-xs text-emerald-300">
                Solutions: {JSON.stringify(whatIfRes.solutions)}
              </div>
              {whatIfRes.defeated.length > 0 && (
                <div className="text-xs text-amber-300">
                  Defeated rules: {whatIfRes.defeated.join(' | ')}
                </div>
              )}
              {whatIfRes.counterfactual && (
                <div className="rounded-lg border border-sky-500/30 bg-sky-500/10 p-3 text-xs space-y-1">
                  <div className="flex items-center gap-1.5 font-semibold text-sky-300">
                    <ArrowRightLeft className="w-3.5 h-3.5" /> Minimal Change to Flip Answer
                  </div>
                  {whatIfRes.counterfactual.changes.map((ch, idx) => (
                    <div key={idx} className="font-mono text-sky-100">
                      {ch.predicate}: {ch.old_value} → {ch.new_value}
                    </div>
                  ))}
                </div>
              )}
              <div className="pt-2 space-y-1">
                {whatIfRes.proofs.map((p, idx) => (
                  <ProofTreeView key={idx} node={p} onSelectSource={jumpSrc} />
                ))}
              </div>
            </>
          )}
        </section>

        <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-2">
          <div className="flex items-center gap-2 text-sm font-semibold">
            <Calculator className="w-4 h-4 text-amber-400" />
            Numeric Requirement Solver (Course Pass given CIA = {ciaMarks}/40)
          </div>
          {reqRes ? (
            reqRes.feasible ? (
              <p className="text-sm text-emerald-300 font-medium">
                Minimum ESE marks needed: <span className="font-mono font-bold">{reqRes.min_value} / 60</span>
              </p>
            ) : (
              <p className="text-sm text-rose-300">
                Infeasible: passing is not possible with CIA {ciaMarks} &lt; 16.
              </p>
            )
          ) : null}
        </section>
      </div>
    </div>
  )
}
