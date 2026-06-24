'use client'

import { useEffect, useMemo, useRef } from 'react'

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
  terminal: boolean
}

const STEPS: Step[] = [
  {
    key: 'queued',
    label: 'Queued',
    detail: (e) =>
      typeof e.payload.ticker === 'string'
        ? `${e.payload.ticker} · ${e.payload.years ?? '?'}y · ${e.payload.scenario ?? 'base'}`
        : null,
    match: (n) => n === 'queued',
    terminal: false,
  },
  {
    key: 'orchestrator.started',
    label: 'Orchestrator kicked off',
    detail: () => 'Created deterministic data → model → QC workflow',
    match: (n) => n === 'orchestrator.started',
    terminal: false,
  },
  {
    key: 'data_worker.started',
    label: 'Fetching EDGAR facts',
    detail: () => 'Calling data.sec.gov XBRL API',
    match: (n) => n === 'data_worker.started',
    terminal: false,
  },
  {
    key: 'data_worker.completed',
    label: 'EDGAR facts loaded',
    detail: (e) => {
      const p = e.payload as Record<string, unknown>
      if (typeof p.company_name === 'string' && typeof p.cik === 'string') {
        const years = Array.isArray(p.years) ? (p.years as unknown[]).join(', ') : ''
        return `${p.company_name} (CIK ${p.cik}) · FY ${years}`
      }
      return null
    },
    match: (n) => n === 'data_worker.completed',
    terminal: false,
  },
  {
    key: 'modeling_worker.started',
    label: 'Building linked model',
    detail: () => 'Building linked three-statement model',
    match: (n) => n === 'modeling_worker.started',
    terminal: false,
  },
  {
    key: 'modeling_worker.completed',
    label: 'Model assembled',
    detail: (e) => {
      const p = e.payload as Record<string, unknown>
      if (isObject(p.files)) {
        return `model.json + ${Object.keys(p.files as Record<string, unknown>).join(', ')} written`
      }
      return 'model.json + model.xlsx written'
    },
    match: (n) => n === 'modeling_worker.completed',
    terminal: false,
  },
  {
    key: 'qc.completed',
    label: 'QC checks evaluated',
    detail: (e) => {
      const p = e.payload as Record<string, unknown>
      const verdict = typeof p.verdict === 'string' ? p.verdict : 'UNKNOWN'
      const checks = isObject(p.checks)
        ? Object.entries(p.checks as Record<string, unknown>)
            .map(([k, v]) => `${k}${v ? '✓' : '✗'}`)
            .join(' · ')
        : ''
      return checks ? `verdict: ${verdict} · ${checks}` : `verdict: ${verdict}`
    },
    match: (n) => n === 'qc.completed',
    terminal: false,
  },
  {
    key: 'orchestrator.completed',
    label: 'Pipeline complete',
    detail: (e) => {
      const p = e.payload as Record<string, unknown>
      if (typeof p.verdict === 'string') return `final verdict: ${p.verdict}`
      return null
    },
    match: (n) => n === 'orchestrator.completed',
    terminal: true,
  },
  {
    key: 'orchestrator.reasoning_completed',
    label: 'Orchestrator executive summary',
    detail: (e) => {
      const p = e.payload as Record<string, unknown>
      const summary = typeof p.summary === 'string' ? p.summary : ''
      return p.mock ? `[mock] ${summary.slice(0, 200)}` : summary.slice(0, 200)
    },
    match: (n) => n === 'orchestrator.reasoning_completed',
    terminal: false,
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
      const idx = event ? events.findIndex((e) => e.id === event.id) : -1
      const laterEvents = idx >= 0 ? events.slice(idx + 1) : []
      const nextMatched = laterEvents.find((e) => STEPS.some((s) => s.match(e.event) && s.key !== step.key))
      let state: 'pending' | 'active' | 'done' = 'pending'
      if (event && !nextMatched) state = 'done'
      else if (event) state = 'active'
      return { step, event, state }
    })
  }, [events])

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight
    }
  }, [events.length])

  return (
    <div
      data-testid="job-timeline"
      className="rounded-2xl border border-white/10 bg-black/30 p-5 font-mono text-[12px] text-zinc-200 backdrop-blur"
    >
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="text-[10px] uppercase tracking-[0.22em] text-zinc-500">
            pipeline
          </div>
          <div className="mt-0.5 text-sm font-semibold text-white">
            {ticker} · {jobId ? jobId.slice(-12) : 'pending dispatch'}
          </div>
        </div>
        <span className="rounded-full border border-white/10 bg-white/5 px-2.5 py-1 text-[10px] uppercase tracking-wider text-zinc-300">
          status: {status}
        </span>
      </div>
      <ol
        ref={scrollRef}
        className="relative max-h-80 space-y-2.5 overflow-y-auto pr-2"
      >
        {matched.map(({ step, event, state }) => {
          const detail = event ? step.detail(event) : null
          const dotClass =
            state === 'done'
              ? 'bg-emerald-400'
              : state === 'active'
                ? 'bg-cyan-400 animate-pulse'
                : 'bg-zinc-600'
          return (
            <li
              key={step.key}
              data-state={state}
              className="flex items-start gap-3 rounded-lg border border-white/5 bg-white/[0.02] p-2.5"
            >
              <span className={`mt-1.5 h-2.5 w-2.5 flex-shrink-0 rounded-full ${dotClass}`} />
              <div className="flex-1">
                <div className="text-[12.5px] text-zinc-100">{step.label}</div>
                {detail ? (
                  <div className="mt-0.5 text-[11px] text-zinc-400">{detail}</div>
                ) : null}
              </div>
              <span className="text-[10px] uppercase tracking-wider text-zinc-500">
                {state}
              </span>
            </li>
          )
        })}
      </ol>
    </div>
  )
}
