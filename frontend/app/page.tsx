'use client'

import React, { FormEvent, useEffect, useMemo, useRef, useState } from 'react'
import ModelViewer from './model'
import JobTimeline, { type JobEvent } from './components/JobTimeline'
import AgentCard, { AGENT_CONFIG, type AgentId } from './components/AgentCard'

type Status = 'idle' | 'queued' | 'running' | 'completed' | 'needs_review' | 'failed'

type ModelPayload = Record<string, unknown>

type State = {
  status: Status
  ticker: string
  years: number
  jobId?: string
  body?: ModelPayload
  error: string | null
  events: JobEvent[]
}

const initialState: State = {
  status: 'idle',
  ticker: 'AAPL',
  years: 5,
  error: null,
  events: [],
}

const DEFAULT_API_BASE_URL = 'http://127.0.0.1:8000'

function resolveApiBase() {
  return process.env.NEXT_PUBLIC_API_BASE_URL || DEFAULT_API_BASE_URL
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function isJobEvent(value: unknown): value is JobEvent {
  if (!isObject(value)) return false
  return (
    typeof value.id === 'number' &&
    typeof value.event === 'string' &&
    typeof value.created_at === 'string' &&
    isObject(value.payload)
  )
}

type AgentView = {
  status: 'idle' | 'active' | 'done' | 'error'
  startedAt: string | null
  completedAt: string | null
  events: JobEvent[]
  outputSummary: string | null
}

function freshAgentView(): AgentView {
  return { status: 'idle', startedAt: null, completedAt: null, events: [], outputSummary: null }
}

function deriveAgentViews(events: JobEvent[]): Record<AgentId, AgentView> {
  const views: Record<AgentId, AgentView> = {
    data: freshAgentView(),
    modeling: freshAgentView(),
    qc: freshAgentView(),
    orchestrator: freshAgentView(),
  }
  for (const evt of events) {
    if (evt.event === 'data_worker.started') {
      views.data.status = 'active'
      views.data.startedAt = evt.created_at
      views.data.events.push(evt)
    } else if (evt.event === 'data_worker.completed') {
      views.data.status = 'done'
      views.data.completedAt = evt.created_at
      views.data.events.push(evt)
    } else if (evt.event.startsWith('data_agent.reasoning_completed')) {
      attachReasoning(views.data, evt)
    } else if (evt.event === 'modeling_worker.started') {
      views.modeling.status = 'active'
      views.modeling.startedAt = evt.created_at
      views.modeling.events.push(evt)
    } else if (evt.event === 'modeling_worker.completed') {
      views.modeling.status = 'done'
      views.modeling.completedAt = evt.created_at
      views.modeling.events.push(evt)
      const summary = buildOutputSummary(evt)
      if (summary) views.modeling.outputSummary = summary
    } else if (evt.event.startsWith('modeling_agent.reasoning_completed')) {
      attachReasoning(views.modeling, evt)
    } else if (evt.event === 'qc.completed') {
      views.qc.status = 'done'
      views.qc.startedAt = views.qc.startedAt ?? evt.created_at
      views.qc.completedAt = evt.created_at
      views.qc.events.push(evt)
      const summary = buildOutputSummary(evt)
      if (summary) views.qc.outputSummary = summary
    } else if (evt.event.startsWith('qc_agent.reasoning_completed')) {
      attachReasoning(views.qc, evt)
    } else if (evt.event === 'orchestrator.started') {
      views.orchestrator.status = 'active'
      views.orchestrator.startedAt = evt.created_at
      views.orchestrator.events.push(evt)
    } else if (evt.event === 'orchestrator.completed') {
      views.orchestrator.status = 'done'
      views.orchestrator.completedAt = evt.created_at
      views.orchestrator.events.push(evt)
      const summary = buildOutputSummary(evt)
      if (summary) views.orchestrator.outputSummary = summary
    } else if (evt.event === 'orchestrator.reasoning_completed') {
      attachReasoning(views.orchestrator, evt)
    } else if (evt.event === 'orchestrator.crashed' || evt.event === 'orchestrator.failed') {
      views.orchestrator.status = 'error'
      views.orchestrator.completedAt = evt.created_at
      views.orchestrator.events.push(evt)
    }
  }
  return views
}

function attachReasoning(view: AgentView, evt: JobEvent): void {
  view.events.push(evt)
  const payload = evt.payload as Record<string, unknown>
  const summary = typeof payload.summary === 'string' ? payload.summary : null
  const mock = payload.mock === true
  if (summary) {
    view.outputSummary = mock ? `mock reasoning — ${summary.slice(0, 220)}` : summary.slice(0, 220)
  }
}

function buildOutputSummary(evt: JobEvent): string | null {
  const payload = evt.payload as Record<string, unknown>
  if (evt.event === 'qc.completed') {
    const verdict = typeof payload.verdict === 'string' ? payload.verdict : 'UNKNOWN'
    const checks = isObject(payload.checks)
      ? Object.entries(payload.checks as Record<string, unknown>)
          .map(([k, v]) => `${k}=${typeof v === 'boolean' ? (v ? '✓' : '✗') : String(v)}`)
          .join(' · ')
      : ''
    return checks ? `verdict: ${verdict} · ${checks}` : `verdict: ${verdict}`
  }
  if (evt.event === 'modeling_worker.completed') {
    const files = isObject(payload.files)
      ? Object.keys(payload.files as Record<string, unknown>).join(', ')
      : ''
    return files ? `wrote ${files}` : 'wrote model artifacts'
  }
  if (evt.event === 'orchestrator.completed') {
    const verdict = typeof payload.verdict === 'string' ? payload.verdict : 'UNKNOWN'
    return `pipeline verdict: ${verdict}`
  }
  return null
}

export default function Page() {
  const [state, setState] = useState<State>(initialState)
  const eventSourceRef = useRef<EventSource | null>(null)
  const jobIdRef = useRef<string | null>(null)

  useEffect(() => {
    return () => {
      if (eventSourceRef.current) {
        eventSourceRef.current.close()
        eventSourceRef.current = null
      }
    }
  }, [])

  const agentViews = useMemo(() => deriveAgentViews(state.events), [state.events])

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const nextTicker = state.ticker.trim().toUpperCase()
    const apiBase = resolveApiBase()

    if (!nextTicker) {
      setState((prev) => ({ ...prev, error: 'Ticker is required.' }))
      return
    }

    if (eventSourceRef.current) {
      eventSourceRef.current.close()
      eventSourceRef.current = null
    }

    setState({
      status: 'queued',
      ticker: nextTicker,
      years: state.years,
      error: null,
      events: [],
    })

    try {
      const response = await fetch(`${apiBase}/jobs`, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ ticker: nextTicker, years: state.years }),
      })

      const dispatch = (await response.json()) as unknown

      if (!response.ok) {
        const detail =
          isObject(dispatch) && typeof dispatch.detail === 'string'
            ? dispatch.detail
            : 'Request failed'
        setState((prev) => ({ ...prev, status: 'failed', error: detail }))
        return
      }

      const jobId =
        isObject(dispatch) && typeof dispatch.job_id === 'string' ? dispatch.job_id : undefined
      const streamPath =
        isObject(dispatch) && typeof dispatch.stream_url === 'string'
          ? dispatch.stream_url
          : jobId
            ? `/jobs/${jobId}/stream`
            : null

      if (!jobId || !streamPath) {
        setState((prev) => ({
          ...prev,
          status: 'failed',
          error: 'Build dispatched but job_id/stream_url were missing.',
        }))
        return
      }

      jobIdRef.current = jobId
      setState((prev) => ({ ...prev, jobId, status: 'queued' }))

      const source = new EventSource(`${apiBase}${streamPath}`)
      eventSourceRef.current = source

      source.addEventListener('error', () => {
        if (source.readyState === EventSource.CLOSED) {
          setState((prev) => {
            if (
              prev.status === 'completed' ||
              prev.status === 'needs_review' ||
              prev.status === 'failed'
            ) {
              return prev
            }
            return { ...prev, status: 'failed', error: 'Stream closed before completion.' }
          })
        }
      })

      const handler = (rawEvent: MessageEvent) => {
        const raw = rawEvent.data
        let parsed: unknown
        try {
          parsed = JSON.parse(raw)
        } catch {
          return
        }
        if (!isJobEvent(parsed)) return

        setState((prev) => {
          const deduped = prev.events.some((e) => e.id === parsed.id)
            ? prev.events
            : [...prev.events, parsed]
          const next: State = { ...prev, events: deduped }
          if (
            parsed.event === 'orchestrator.started' ||
            parsed.event === 'data_worker.started' ||
            parsed.event === 'modeling_worker.started'
          ) {
            next.status = 'running'
          }
          if (parsed.event === 'orchestrator.completed') {
            const payload = parsed.payload as Record<string, unknown>
            next.status = payload.verdict === 'PASS' ? 'completed' : 'needs_review'
          }
          if (parsed.event === 'orchestrator.failed' || parsed.event === 'orchestrator.crashed') {
            next.status = 'failed'
            const errMsg =
              typeof parsed.payload.error === 'string' ? parsed.payload.error : 'Build failed'
            next.error = errMsg
          }
          return next
        })
      }

      const KNOWN_EVENTS = [
        'queued',
        'orchestrator.started',
        'data_worker.started',
        'data_worker.completed',
        'modeling_worker.started',
        'modeling_worker.completed',
        'qc.completed',
        'orchestrator.completed',
        'orchestrator.failed',
        'orchestrator.crashed',
      ]
      for (const evt of KNOWN_EVENTS) {
        source.addEventListener(evt, handler as EventListener)
      }
      source.onmessage = handler

      const unwatch = setInterval(async () => {
        if (!eventSourceRef.current || eventSourceRef.current !== source) {
          clearInterval(unwatch)
          return
        }
        setState((prev) => {
          if (prev.status === 'completed' || prev.status === 'needs_review') {
            clearInterval(unwatch)
            queueMicrotask(async () => {
              try {
                const modelResponse = await fetch(`${apiBase}/api/models/${jobId}`)
                const modelJson = (await modelResponse.json()) as unknown
                if (modelResponse.ok && isObject(modelJson)) {
                  setState((current) => ({ ...current, body: modelJson }))
                }
              } catch (err) {
                setState((current) => ({
                  ...current,
                  error: err instanceof Error ? err.message : 'Model fetch failed',
                }))
              } finally {
                source.close()
                if (eventSourceRef.current === source) eventSourceRef.current = null
              }
            })
            return prev
          }
          if (prev.status === 'failed') {
            clearInterval(unwatch)
            source.close()
            if (eventSourceRef.current === source) eventSourceRef.current = null
            return prev
          }
          return prev
        })
      }, 250)
    } catch (error) {
      setState((prev) => ({
        ...prev,
        status: 'failed',
        error: error instanceof Error ? error.message : 'Network error',
      }))
    }
  }

  const apiBase = resolveApiBase()
  const showViewer =
    (state.status === 'completed' || state.status === 'needs_review') &&
    typeof state.jobId === 'string' &&
    isObject(state.body)
  const showTimeline =
    state.status === 'queued' ||
    state.status === 'running' ||
    state.status === 'completed' ||
    state.status === 'needs_review' ||
    state.status === 'failed'

  return (
    <div className="relative min-h-[100dvh]">
      <nav className="sticky top-0 z-20 border-b border-white/10 bg-[#04130f]/70 backdrop-blur-xl">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-6 py-4">
          <a className="flex items-center gap-3 font-black tracking-tight" href="#top">
            <span className="grid h-9 w-9 place-items-center rounded-xl bg-gradient-to-br from-emerald-400 to-cyan-400 text-sm font-black text-[#03130f] shadow-lg shadow-emerald-500/20">
              3S
            </span>
            <span className="text-[15px] text-white">ThreeStatement Auto</span>
          </a>
          <div className="flex items-center gap-3 text-[12px] font-semibold text-zinc-300">
            <span className="hidden rounded-full border border-white/10 bg-white/5 px-3 py-1.5 font-mono sm:inline">
              powered by MiniMax-M3 · B AI
            </span>
            <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-400/30 bg-emerald-500/10 px-3 py-1.5 text-emerald-200">
              <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-emerald-400" />
              live
            </span>
          </div>
        </div>
      </nav>

      <main id="top" className="mx-auto w-full max-w-7xl px-6 py-12">
        <section className="grid gap-10 md:grid-cols-[1.2fr_0.8fr] md:items-center">
          <div>
            <span className="inline-flex items-center gap-2 rounded-full border border-white/10 bg-white/5 px-3 py-1.5 text-[12px] font-semibold text-emerald-200">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-400 shadow-[0_0_0_5px_rgba(34,197,94,0.18)]" />
              multi-agent pipeline
            </span>
            <h1 className="mt-5 text-4xl font-black leading-[1.02] tracking-tight md:text-6xl">
              <span className="bg-gradient-to-br from-white via-emerald-100 to-cyan-200 bg-clip-text text-transparent">
                Build a linked three-statement
              </span>
              <br />
              <span className="bg-gradient-to-br from-emerald-200 via-cyan-200 to-lime-200 bg-clip-text text-transparent">
                model from SEC filings.
              </span>
            </h1>
            <p className="mt-5 max-w-xl text-[15px] leading-relaxed text-zinc-300">
              Four agents — orchestrator, data fetcher, model builder, and QC — work in
              concert to produce an auditable IS / BS / CFS workbook with live formulas.
              Watch the build run, see each agent&apos;s reasoning, then download the
              spreadsheet.
            </p>
          </div>

          <form
            onSubmit={handleSubmit}
            className="rounded-3xl border border-white/10 bg-white/[0.04] p-6 shadow-[0_28px_90px_rgba(0,0,0,0.42)] backdrop-blur-md"
          >
            <div className="mb-4 flex items-center justify-between">
              <h2 className="text-sm font-semibold uppercase tracking-[0.18em] text-zinc-300">
                New build
              </h2>
              <span className="font-mono text-[10.5px] uppercase tracking-wider text-zinc-500">
                ticker · horizon
              </span>
            </div>
            <div className="grid gap-3 sm:grid-cols-[1fr_5.5rem]">
              <label className="flex flex-col gap-1.5 text-[12px] font-semibold uppercase tracking-wider text-zinc-400">
                <span>Ticker</span>
                <input
                  name="ticker"
                  value={state.ticker}
                  onChange={(e) =>
                    setState((prev) => ({ ...prev, ticker: e.target.value.toUpperCase() }))
                  }
                  maxLength={10}
                  placeholder="AAPL"
                  className="rounded-xl border border-white/10 bg-black/40 px-4 py-3 font-mono text-base text-white outline-none focus:border-emerald-400/50"
                />
              </label>
              <label className="flex flex-col gap-1.5 text-[12px] font-semibold uppercase tracking-wider text-zinc-400">
                <span>Years</span>
                <input
                  name="years"
                  type="number"
                  min={1}
                  max={10}
                  value={state.years}
                  onChange={(e) =>
                    setState((prev) => ({
                      ...prev,
                      years: Math.max(1, Math.min(10, Number(e.target.value) || 1)),
                    }))
                  }
                  className="rounded-xl border border-white/10 bg-black/40 px-4 py-3 font-mono text-base text-white outline-none focus:border-emerald-400/50"
                />
              </label>
            </div>
            <button
              type="submit"
              disabled={state.status === 'queued' || state.status === 'running'}
              className="mt-5 inline-flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-br from-emerald-400 to-cyan-400 px-5 py-3.5 text-sm font-bold text-[#03130f] shadow-lg shadow-emerald-500/30 transition hover:translate-y-[-1px] disabled:opacity-60"
            >
              {state.status === 'queued' || state.status === 'running' ? (
                <>
                  <span className="h-2 w-2 animate-pulse rounded-full bg-[#03130f]" />
                  Building…
                </>
              ) : (
                <>Build model →</>
              )}
            </button>
            <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-[11px] text-zinc-500">
              <span>
                Source: <span className="font-mono text-zinc-300">data.sec.gov</span>
              </span>
              {state.jobId ? (
                <span className="font-mono text-zinc-400">
                  job: {state.jobId.slice(-12)}
                </span>
              ) : null}
            </div>
          </form>
        </section>

        {showTimeline ? (
          <section className="mt-14">
            <div className="mb-6 flex items-end justify-between gap-4">
              <div>
                <p className="text-[11px] font-bold uppercase tracking-[0.22em] text-emerald-300/80">
                  live · agents
                </p>
                <h2 className="mt-1 text-2xl font-bold tracking-tight text-white md:text-3xl">
                  Multi-agent run for {state.ticker}
                </h2>
              </div>
              <span
                className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-[11px] font-bold uppercase tracking-wider ${
                  state.status === 'completed'
                    ? 'border-emerald-400/30 bg-emerald-500/15 text-emerald-200'
                    : state.status === 'failed'
                      ? 'border-rose-400/40 bg-rose-500/15 text-rose-200'
                      : state.status === 'needs_review'
                        ? 'border-yellow-400/30 bg-yellow-500/15 text-yellow-200'
                        : 'border-cyan-400/30 bg-cyan-500/15 text-cyan-200'
                }`}
              >
                <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-current" />
                {state.status}
              </span>
            </div>

            <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
              {(['orchestrator', 'data', 'modeling', 'qc'] as const).map((id) => (
                <AgentCard
                  key={id}
                  config={AGENT_CONFIG[id]}
                  status={agentViews[id].status}
                  startedAt={agentViews[id].startedAt}
                  completedAt={agentViews[id].completedAt}
                  events={agentViews[id].events}
                  outputSummary={agentViews[id].outputSummary}
                />
              ))}
            </div>

            <details className="mt-6 rounded-2xl border border-white/10 bg-white/[0.03] p-4 backdrop-blur-md">
              <summary className="cursor-pointer text-[12px] font-semibold uppercase tracking-wider text-zinc-300">
                Event stream · {state.events.length} events
              </summary>
              <div className="mt-3">
                <JobTimeline
                  events={state.events}
                  status={state.status}
                  ticker={state.ticker}
                  jobId={state.jobId}
                />
              </div>
            </details>
          </section>
        ) : null}

        {state.status === 'failed' && state.error && !showViewer && (
          <div className="mt-10 rounded-2xl border border-rose-400/30 bg-rose-500/10 p-5 text-sm text-rose-100 backdrop-blur">
            <div className="font-semibold uppercase tracking-wider">Build failed</div>
            <div className="mt-2 font-mono text-[12.5px]">{state.error}</div>
          </div>
        )}

        {showViewer && typeof state.jobId === 'string' && isObject(state.body) && (
          <section className="mt-14">
            <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
              <div>
                <p className="text-[11px] font-bold uppercase tracking-[0.22em] text-emerald-300/80">
                  output · workbook
                </p>
                <h2 className="mt-1 text-2xl font-bold tracking-tight text-white md:text-3xl">
                  {state.ticker} three-statement model
                </h2>
              </div>
              <a
                href={`${apiBase}/api/models/${state.jobId}/download`}
                className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-br from-emerald-400 to-cyan-400 px-5 py-3 text-sm font-bold text-[#03130f] shadow-lg shadow-emerald-500/30 transition hover:translate-y-[-1px]"
              >
                Download XLSX ↓
              </a>
            </div>
            <div className="rounded-3xl border border-white/10 bg-white/[0.03] p-2 backdrop-blur-md">
              <ModelViewer initial={{ ok: true, body: state.body, paramsJobId: state.jobId }} />
            </div>
          </section>
        )}

        <footer className="mt-20 border-t border-white/10 pt-8 text-center text-[12px] text-zinc-500">
          <p>
            Built with FastAPI · Next.js · OpenPyXL · MiniMax-M3 (B AI) ·{' '}
            <span className="font-mono text-zinc-300">data.sec.gov</span> XBRL
          </p>
        </footer>
      </main>
    </div>
  )
}
