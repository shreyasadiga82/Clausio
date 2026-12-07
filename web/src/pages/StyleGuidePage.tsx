import { Sparkles } from 'lucide-react'
import { useState } from 'react'
import { ProofTreeView } from '../components/ProofTreeView'
import { CodeEditor } from '../components/ui/CodeEditor'
import { CodeBlock, DataTable, DiffView, Stepper, ThresholdBar } from '../components/ui/DataDisplay'
import { EmptyState, ErrorState, HoverCard, Modal, Popover, Skeleton, Tooltip } from '../components/ui/Overlays'
import {
  Badge,
  Button,
  Card,
  IconButton,
  Input,
  MetricCard,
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

export function StyleGuidePage() {
  const { theme, toggleTheme, pushToast } = useClausio()
  const [sliderVal, setSliderVal] = useState(72)
  const [toggleVal, setToggleVal] = useState(true)
  const [segVal, setSegVal] = useState('auto')
  const [modalOpen, setModalOpen] = useState(false)
  const [editorVal, setEditorVal] = useState(
    'rule R12 priority=5 source="4.2":\n  IF student(S) AND attendance(S, A) AND A < 75\n  THEN exam_eligible(S, no)',
  )

  return (
    <div className="space-y-6 pb-12">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[28px] font-semibold tracking-[-0.02em] text-[var(--text-1)]">
            Clausio Design System · /styleguide
          </h1>
          <p className="text-[13px] text-[var(--text-2)]">
            Token parity verification and reusable primitive inventory in {theme} theme.
          </p>
        </div>
        <Button variant="primary" onClick={toggleTheme}>
          Toggle {theme === 'dark' ? 'Light' : 'Dark'} Theme
        </Button>
      </div>

      {/* Tokens */}
      <Card className="space-y-3">
        <h2 className="text-[16px] font-semibold">Color &amp; Semantic Tokens</h2>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 md:grid-cols-7">
          {[
            ['--bg', 'Background'],
            ['--surface-1', 'Surface 1'],
            ['--surface-2', 'Surface 2'],
            ['--accent', 'Accent Teal'],
            ['--success', 'Success'],
            ['--warning', 'Warning'],
            ['--danger', 'Danger'],
          ].map(([cssVar, label]) => (
            <div key={cssVar} className="rounded-[12px] border border-[var(--border)] bg-[var(--surface-2)] p-2.5">
              <div className="h-8 w-full rounded-[8px] border border-[var(--border)]" style={{ backgroundColor: `var(${cssVar})` }} />
              <div className="mt-1.5 text-[12px] font-medium">{label}</div>
              <div className="font-mono text-[10px] text-[var(--text-3)]">{cssVar}</div>
            </div>
          ))}
        </div>
      </Card>

      {/* Controls */}
      <Card className="space-y-4">
        <h2 className="text-[16px] font-semibold">Buttons, Badges &amp; Inputs</h2>
        <div className="flex flex-wrap items-center gap-2.5">
          <Button variant="primary">Primary Action</Button>
          <Button variant="secondary">Secondary Action</Button>
          <Button variant="ghost">Ghost Action</Button>
          <Button variant="danger">Danger Action</Button>
          <Button variant="primary" loading>
            Loading
          </Button>
          <IconButton label="Sparkle icon">
            <Sparkles className="h-4 w-4" />
          </IconButton>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Badge tone="neutral">Neutral</Badge>
          <Badge tone="accent" mono>rule:R12</Badge>
          <Badge tone="success">High · 96%</Badge>
          <Badge tone="warning">Assumption</Badge>
          <Badge tone="danger">Conflict</Badge>
          <Badge tone="info" mono>Cl. 4.3 · p.2</Badge>
        </div>

        <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
          <Input placeholder="Standard text input..." />
          <Select
            value={segVal}
            onValueChange={setSegVal}
            options={[
              { value: 'auto', label: 'Auto Mode' },
              { value: 'why', label: 'Why Mode' },
              { value: 'what_if', label: 'What-If Mode' },
            ]}
          />
          <SegmentedControl
            value={segVal}
            onChange={setSegVal}
            ariaLabel="Segmented sample"
            options={[
              { value: 'auto', label: 'Auto' },
              { value: 'why', label: 'Why' },
              { value: 'what_if', label: 'What-If' },
            ]}
          />
        </div>

        <div className="grid grid-cols-1 items-center gap-6 md:grid-cols-2">
          <div>
            <div className="mb-1 text-[12px] text-[var(--text-2)]">Slider ({sliderVal}%)</div>
            <Slider value={sliderVal} onValueChange={setSliderVal} ariaLabel="Demo slider" />
          </div>
          <div className="flex items-center gap-3">
            <Toggle checked={toggleVal} onCheckedChange={setToggleVal} ariaLabel="Demo toggle" />
            <span className="text-[13px] text-[var(--text-2)]">Radix Switch ({toggleVal ? 'On' : 'Off'})</span>
          </div>
        </div>
      </Card>

      {/* Overlays & Complex Displays */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <Card className="space-y-4">
          <h2 className="text-[16px] font-semibold">Overlays &amp; Tabs</h2>
          <div className="flex flex-wrap gap-2">
            <Tooltip content="Tooltip rendered cleanly above target">
              <Button size="sm" variant="secondary">Hover Tooltip</Button>
            </Tooltip>
            <HoverCard trigger={<Button size="sm" variant="secondary">Citation HoverCard</Button>}>
              <div className="text-[12px]">Clause 4.3: Medical exception covers 65%-74% attendance.</div>
            </HoverCard>
            <Popover trigger={<Button size="sm" variant="secondary">Popover Menu</Button>}>
              <div className="text-[12px]">Interactive popover container.</div>
            </Popover>
            <Button size="sm" variant="secondary" onClick={() => setModalOpen(true)}>
              Open Modal
            </Button>
            <Button
              size="sm"
              variant="secondary"
              onClick={() => pushToast({ title: 'Styleguide Toast', description: 'Delivered cleanly bottom-right.', variant: 'info' })}
            >
              Trigger Toast
            </Button>
          </div>
          <Tabs defaultValue="t1">
            <TabsList>
              <TabsTrigger value="t1">Stepper</TabsTrigger>
              <TabsTrigger value="t2">ThresholdBar</TabsTrigger>
              <TabsTrigger value="t3">DiffView</TabsTrigger>
            </TabsList>
            <TabsContent value="t1" className="mt-3">
              <Stepper
                steps={[
                  { label: 'Reading', status: 'done' },
                  { label: 'Structuring', status: 'done' },
                  { label: 'Extracting', status: 'active' },
                  { label: 'Building KB', status: 'pending' },
                ]}
              />
            </TabsContent>
            <TabsContent value="t2" className="mt-3">
              <ThresholdBar domainMin={0} domainMax={100} feasibleMin={65} feasibleMax={100} unit="%" />
            </TabsContent>
            <TabsContent value="t3" className="mt-3">
              <DiffView added={['R_NEW_1']} removed={['R_OLD_2']} />
            </TabsContent>
          </Tabs>
        </Card>

        <Card className="space-y-4">
          <h2 className="text-[16px] font-semibold">CodeEditor &amp; ProofTree</h2>
          <CodeEditor value={editorVal} onChange={setEditorVal} height="130px" />
          <ProofTreeView
            proofs={[
              {
                goal: 'exam_eligible(me, yes)',
                status: 'proved',
                rule_id: 'R12e',
                rule_priority: 9,
                bindings: { A: '68%' },
                defeated_by: [],
                note: 'Medical exception applied',
                children: [
                  { goal: 'attendance(me, 68%)', status: 'fact', bindings: {}, children: [], defeated_by: [], note: '' },
                ],
              },
            ]}
          />
        </Card>
      </div>

      {/* States & Table */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
        <MetricCard label="Sample Metric" value={96.8} decimals={1} suffix="%" icon={<Sparkles className="h-4 w-4" />} />
        <EmptyState title="Empty State" description="Shown gracefully when filters match zero rows." />
        <div className="space-y-3">
          <ErrorState message="Validation failed cleanly with actionable context." />
          <Skeleton className="h-8 w-full" />
        </div>
      </div>

      <DataTable
        rows={[
          { id: 'R12', pred: 'exam_eligible', prio: 5, cl: '4.2' },
          { id: 'R12e', pred: 'exam_eligible', prio: 9, cl: '4.3' },
        ]}
        rowKey={(r) => r.id}
        height={180}
        columns={[
          { key: 'id', header: 'Rule', sortValue: (r) => r.id, render: (r) => <span className="font-mono">{r.id}</span> },
          { key: 'pred', header: 'Head Predicate', sortValue: (r) => r.pred, render: (r) => r.pred },
          { key: 'prio', header: 'Priority', sortValue: (r) => r.prio, render: (r) => <span className="font-mono">{r.prio}</span> },
          { key: 'cl', header: 'Clause', sortValue: (r) => r.cl, render: (r) => <Badge tone="info" mono>Cl. {r.cl}</Badge> },
        ]}
      />

      <CodeBlock code="?- exam_eligible(me, Outcome) WITH attendance(me, 68[%])." language="querylang" />

      <Modal open={modalOpen} onOpenChange={setModalOpen} title="Glass Dialog Modal">
        <p className="text-[13px] text-[var(--text-2)]">Modal built with Radix Dialog and backdrop glass blur.</p>
      </Modal>
    </div>
  )
}
