'use client'

import { useEffect, useMemo, useRef } from 'react'

import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'

export type JobEvent = {
  id: number
  event: string
  payload: Record<string, unknown>
  created_at: string
}

type JobTimelineProps = {
  events: JobEvent[]
  status: string
  ticker: string
  jobId?: string
}

type Step = {
  key: string
  label: string
  detail: (event: JobEvent) => string | null
  match: (eventName: string) => boolean
}

const STEPS: Step[] = [
  {
    key: 'queued',
    label: 'Queued for build',
    detail: (e) => typeof e.payload.ticker === 'string' ? `${e.payload.ticker} | ${e.payload.years ?? '?'}y | ${e.payload.scenario ?? 'base'}` : null,
    match: (n) => n === 'queued',
  },
  {
    key: 'orchestrator.started',
    label: 'Run started',
    detail: () => 'Started data, model, and QC steps',
    match: (n) => n === 'orchestrator.started',
  },
  {
    key: 'data_worker.started',
    label: 'Reading SEC companyfacts',
    detail: () => 'Looking for annual XBRL facts for this ticker',
    match: (n) => n === 'data_worker.started',
  },
  {
    key: 'data_worker.completed',
    label: 'Filing data loaded',
    detail: (e) => {
      const payload = e.payload as Record<string, unknown>
      const company = typeof payload.company === 'string' ? payload.company : typeof payload.company_name === 'string' ? payload.company_name : null
      const years = Array.isArray(payload.fiscal_years) ? (payload.fiscal_years as unknown[]).join(', ') : Array.isArray(payload.years) ? (payload.years as unknown[]).join(', ') : ''
      if (company && typeof payload.cik === 'string') return `${company} (CIK ${payload.cik}) | FY ${years}`
      return null
    },
    match: (n) => n === 'data_worker.completed',
  },
  {
    key: 'modeling_worker.started',
    label: 'Assembling statements',
    detail: () => 'Linking income statement, balance sheet, and cash flow',
    match: (n) => n === 'modeling_worker.started',
  },
  {
    key: 'modeling_worker.completed',
    label: 'Workbook assembled',
    detail: (e) => {
      const payload = e.payload as Record<string, unknown>
      if (isObject(payload.files)) return `model.json + ${Object.keys(payload.files as Record<string, unknown>).join(', ')} written`
      return 'Model JSON and workbook written'
    },
    match: (n) => n === 'modeling_worker.completed',
  },
  {
    key: 'qc.completed',
    label: 'Model checks evaluated',
    detail: (e) => {
      const payload = e.payload as Record<string, unknown>
      const verdict = typeof payload.verdict === 'string' ? payload.verdict : 'UNKNOWN'
      const checks = isObject(payload.checks) ? (payload.checks as Record<string, unknown>) : {}
      const parts = [
        typeof payload.calculation_integrity === 'string' ? `calculation: ${payload.calculation_integrity}` : null,
        typeof payload.decision_readiness === 'string' ? `readiness: ${payload.decision_readiness}` : null,
        typeof checks.balance_sheet_check_pass === 'boolean' ? `BS: ${checks.balance_sheet_check_pass ? 'PASS' : 'FAIL'}` : null,
        typeof checks.cash_reconciliation_pass === 'boolean' ? `cash: ${checks.cash_reconciliation_pass ? 'PASS' : 'FAIL'}` : null,
      ].filter(Boolean).join(' | ')
      return parts ? `verdict: ${verdict} | ${parts}` : `verdict: ${verdict}`
    },
    match: (n) => n === 'qc.completed',
  },
  {
    key: 'data_worker.failed',
    label: 'No usable SEC filing history',
    detail: (e) => typeof e.payload.error === 'string' ? e.payload.error.slice(0, 220) : 'No usable SEC filing history',
    match: (n) => n === 'data_worker.failed' || n === 'data_agent.crashed',
  },
  {
    key: 'modeling_worker.failed',
    label: 'Statement build failed',
    detail: (e) => typeof e.payload.error === 'string' ? e.payload.error.slice(0, 220) : 'Modeling worker failed',
    match: (n) => n === 'modeling_worker.failed' || n === 'modeling_agent.crashed',
  },
  {
    key: 'qc_worker.failed',
    label: 'Model checks failed',
    detail: (e) => typeof e.payload.error === 'string' ? e.payload.error.slice(0, 220) : 'QC worker failed',
    match: (n) => n === 'qc_worker.failed' || n === 'qc_agent.crashed',
  },
  {
    key: 'orchestrator.failed',
    label: 'Run failed',
    detail: (e) => typeof e.payload.error === 'string' ? e.payload.error.slice(0, 220) : 'Run failed',
    match: (n) => n === 'orchestrator.failed' || n === 'orchestrator.crashed',
  },
  {
    key: 'orchestrator.completed',
    label: 'Run complete',
    detail: (e) => typeof e.payload.verdict === 'string' ? `verdict: ${e.payload.verdict}` : null,
    match: (n) => n === 'orchestrator.completed',
  },
  {
    key: 'orchestrator.reasoning_completed',
    label: 'Orchestrator executive summary',
    detail: (e) => {
      const summary = typeof e.payload.summary === 'string' ? e.payload.summary : ''
      return e.payload.mock ? `[mock] ${summary.slice(0, 200)}` : summary.slice(0, 200)
    },
    match: (n) => n === 'orchestrator.reasoning_completed',
  },
]

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function findEventForStep(step: Step, events: JobEvent[]): JobEvent | null {
  for (const event of events) {
    if (step.match(event.event)) return event
  }
  return null
}

export default function JobTimeline({ events, status, ticker, jobId }: JobTimelineProps) {
  const scrollRef = useRef<HTMLOListElement | null>(null)

  const matched = useMemo(() => {
    return STEPS.map((step) => {
      const event = findEventForStep(step, events)
      const idx = event ? events.findIndex((entry) => entry.id === event.id) : -1
      const laterEvents = idx >= 0 ? events.slice(idx + 1) : []
      const nextMatched = laterEvents.find((entry) => STEPS.some((candidate) => candidate.match(entry.event) && candidate.key !== step.key))
      let state: 'pending' | 'active' | 'done' = 'pending'
      if (event && !nextMatched) state = 'done'
      else if (event) state = 'active'
      return { step, event, state }
    })
  }, [events])

  useEffect(() => {
    if (scrollRef.current) scrollRef.current.scrollTop = scrollRef.current.scrollHeight
  }, [events.length])

  return (
    <Card data-testid="job-timeline">
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <CardTitle className="text-base">Pipeline timeline</CardTitle>
            <CardDescription className="mt-1">{ticker} | {jobId ? jobId.slice(-12) : 'pending dispatch'}</CardDescription>
          </div>
          <Badge variant="outline">status: {status}</Badge>
        </div>
      </CardHeader>
      <CardContent>
        <ol ref={scrollRef} className="flex max-h-96 flex-col gap-3 overflow-y-auto pr-1">
          {matched.map(({ step, event, state }) => {
            const detail = event ? step.detail(event) : null
            return (
              <li key={step.key} data-state={state} className="rounded-lg border bg-muted/20 p-3">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <div className="font-medium text-foreground">{step.label}</div>
                    {detail ? <div className="mt-1 text-sm text-muted-foreground">{detail}</div> : null}
                  </div>
                  <Badge variant={state === 'done' ? 'secondary' : state === 'active' ? 'outline' : 'outline'}>{state}</Badge>
                </div>
              </li>
            )
          })}
        </ol>
      </CardContent>
    </Card>
  )
}
