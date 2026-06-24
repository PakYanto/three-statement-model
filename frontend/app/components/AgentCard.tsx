'use client'

import { useMemo } from 'react'
import type { JobEvent } from './JobTimeline'

export type AgentId = 'data' | 'modeling' | 'qc' | 'orchestrator'

type AgentConfig = {
  id: AgentId
  name: string
  role: string
  model: string
  accent: 'green' | 'cyan' | 'lime' | 'yellow'
  icon: string
}

export const AGENT_CONFIG: Record<AgentId, AgentConfig> = {
  data: {
    id: 'data',
    name: 'Data Agent',
    role: 'Fetches EDGAR XBRL company facts and resolves CIK + fiscal years.',
    model: 'MiniMax-M3 (B AI)',
    accent: 'cyan',
    icon: '◉',
  },
  modeling: {
    id: 'modeling',
    name: 'Modeling Agent',
    role: 'Builds linked IS / BS / CFS from historical facts with formulas.',
    model: 'MiniMax-M3 (B AI)',
    accent: 'green',
    icon: '◐',
  },
  qc: {
    id: 'qc',
    name: 'QC Agent',
    role: 'Runs balance, cash reconciliation, and integrity gates.',
    model: 'MiniMax-M3 (B AI)',
    accent: 'lime',
    icon: '◑',
  },
  orchestrator: {
    id: 'orchestrator',
    name: 'Orchestrator',
    role: 'Dispatches the pipeline, watches for crashes, surfaces verdicts.',
    model: 'MiniMax-M3 (B AI)',
    accent: 'yellow',
    icon: '◆',
  },
}

const ACCENT_RING: Record<AgentConfig['accent'], string> = {
  cyan: 'ring-cyan-400/40',
  green: 'ring-emerald-400/40',
  lime: 'ring-lime-400/40',
  yellow: 'ring-yellow-400/40',
}

const ACCENT_BG: Record<AgentConfig['accent'], string> = {
  cyan: 'bg-cyan-500/10 text-cyan-200 border-cyan-400/30',
  green: 'bg-emerald-500/10 text-emerald-200 border-emerald-400/30',
  lime: 'bg-lime-500/10 text-lime-200 border-lime-400/30',
  yellow: 'bg-yellow-500/10 text-yellow-200 border-yellow-400/30',
}

const ACCENT_DOT: Record<AgentConfig['accent'], string> = {
  cyan: 'bg-cyan-400',
  green: 'bg-emerald-400',
  lime: 'bg-lime-400',
  yellow: 'bg-yellow-400',
}

type AgentCardProps = {
  config: AgentConfig
  status: 'idle' | 'active' | 'done' | 'error'
  startedAt?: string | null
  completedAt?: string | null
  events: JobEvent[]
  outputSummary?: string | null
}

const STATUS_LABEL: Record<AgentCardProps['status'], string> = {
  idle: 'idle',
  active: 'running',
  done: 'done',
  error: 'failed',
}

const STATUS_STYLE: Record<AgentCardProps['status'], string> = {
  idle: 'bg-white/5 text-zinc-300 border-white/10',
  active: 'bg-cyan-500/15 text-cyan-100 border-cyan-400/30',
  done: 'bg-emerald-500/15 text-emerald-100 border-emerald-400/30',
  error: 'bg-rose-500/15 text-rose-100 border-rose-400/40',
}

function relativeTime(iso?: string | null): string {
  if (!iso) return '—'
  const t = new Date(iso).getTime()
  if (Number.isNaN(t)) return '—'
  const ms = Date.now() - t
  if (ms < 1000) return 'just now'
  if (ms < 60_000) return `${Math.round(ms / 1000)}s ago`
  if (ms < 3_600_000) return `${Math.round(ms / 60_000)}m ago`
  return new Date(iso).toLocaleTimeString()
}

export default function AgentCard({
  config,
  status,
  startedAt,
  completedAt,
  events,
  outputSummary,
}: AgentCardProps) {
  const accentRing = ACCENT_RING[config.accent]
  const accentBg = ACCENT_BG[config.accent]
  const accentDot = ACCENT_DOT[config.accent]
  const isActive = status === 'active'

  const lastLog = useMemo(() => {
    if (events.length === 0) return 'waiting for tasks'
    const last = events[events.length - 1]
    const eventLabel = last.event.replace(/_/g, ' ').replace(/\./, ' · ')
    const detail = summarizePayload(last)
    return detail ? `${eventLabel} — ${detail}` : eventLabel
  }, [events])

  return (
    <div
      data-testid={`agent-card-${config.id}`}
      className={`relative overflow-hidden rounded-[22px] border border-white/10 bg-white/[0.04] p-5 backdrop-blur-md ring-0 transition-all ${
        isActive ? `ring-1 ${accentRing} pulse-ring` : ''
      }`}
    >
      <div className="absolute -top-16 -right-10 h-40 w-40 rounded-full bg-white/[0.03] blur-3xl" aria-hidden />
      <header className="relative flex items-start justify-between gap-3">
        <div className="flex items-center gap-3">
          <div
            className={`flex h-11 w-11 items-center justify-center rounded-2xl text-lg font-black ${accentBg}`}
          >
            {config.icon}
          </div>
          <div>
            <h3 className="text-base font-semibold tracking-tight text-white">{config.name}</h3>
            <p className="mt-0.5 text-[11px] uppercase tracking-[0.18em] text-zinc-400">
              {config.role}
            </p>
          </div>
        </div>
        <span
          className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[10px] font-bold uppercase tracking-wider ${STATUS_STYLE[status]}`}
        >
          <span
            className={`h-1.5 w-1.5 rounded-full ${
              isActive ? `${accentDot} animate-pulse` : 'bg-current opacity-60'
            }`}
            aria-hidden
          />
          {STATUS_LABEL[status]}
        </span>
      </header>

      <div className="relative mt-4 space-y-2.5 text-[12.5px] leading-relaxed">
        <div className="flex items-center justify-between text-zinc-300">
          <span className="text-zinc-500">model</span>
          <span className="rounded-full border border-white/10 bg-white/[0.04] px-2 py-0.5 font-mono text-[11px] text-zinc-200">
            {config.model}
          </span>
        </div>
        <div className="flex items-center justify-between text-zinc-300">
          <span className="text-zinc-500">started</span>
          <span className="font-mono text-[11px] text-zinc-200">{relativeTime(startedAt)}</span>
        </div>
        <div className="flex items-center justify-between text-zinc-300">
          <span className="text-zinc-500">finished</span>
          <span className="font-mono text-[11px] text-zinc-200">
            {status === 'done' ? relativeTime(completedAt) : relativeTime(completedAt)}
          </span>
        </div>
      </div>

      <div className="relative mt-4 rounded-xl border border-white/10 bg-black/30 p-3 font-mono text-[11.5px] leading-snug text-zinc-200">
        <div className="mb-1 text-[10px] uppercase tracking-wider text-zinc-500">latest log</div>
        <div className="truncate">{lastLog}</div>
      </div>

      {outputSummary ? (
        <div className="relative mt-3 rounded-xl border border-white/10 bg-white/[0.04] p-3 text-[12px] leading-relaxed text-zinc-100">
          <div className="mb-1 text-[10px] uppercase tracking-wider text-zinc-500">output</div>
          {outputSummary}
        </div>
      ) : null}
    </div>
  )
}

function summarizePayload(event: JobEvent): string {
  const payload = event.payload
  if (!payload || typeof payload !== 'object') return ''
  const keys = Object.keys(payload as Record<string, unknown>)
  if (keys.length === 0) return ''
  const nice: Record<string, unknown> = {}
  for (const k of keys) {
    const v = (payload as Record<string, unknown>)[k]
    if (typeof v === 'string' || typeof v === 'number' || typeof v === 'boolean') {
      nice[k] = v
    } else if (Array.isArray(v)) {
      nice[k] = `[${v.length} items]`
    } else {
      nice[k] = '{…}'
    }
  }
  return Object.entries(nice)
    .slice(0, 3)
    .map(([k, v]) => `${k}=${String(v).slice(0, 40)}`)
    .join(' · ')
}
