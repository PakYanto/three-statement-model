'use client'

import { useMemo } from 'react'

import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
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
    icon: 'D',
  },
  modeling: {
    id: 'modeling',
    name: 'Modeling Agent',
    role: 'Builds linked IS / BS / CFS from historical facts with formulas.',
    model: 'MiniMax-M3 (B AI)',
    accent: 'green',
    icon: 'M',
  },
  qc: {
    id: 'qc',
    name: 'QC Agent',
    role: 'Runs balance, cash reconciliation, and integrity gates.',
    model: 'MiniMax-M3 (B AI)',
    accent: 'lime',
    icon: 'Q',
  },
  orchestrator: {
    id: 'orchestrator',
    name: 'Orchestrator',
    role: 'Dispatches the pipeline, watches for crashes, surfaces verdicts.',
    model: 'MiniMax-M3 (B AI)',
    accent: 'yellow',
    icon: 'O',
  },
}

const ACCENT_STYLES: Record<AgentConfig['accent'], string> = {
  cyan: 'border-cyan-200 bg-cyan-50 text-cyan-800',
  green: 'border-emerald-200 bg-emerald-50 text-emerald-800',
  lime: 'border-lime-200 bg-lime-50 text-lime-800',
  yellow: 'border-amber-200 bg-amber-50 text-amber-800',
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

const STATUS_VARIANT: Record<AgentCardProps['status'], 'outline' | 'secondary' | 'destructive'> = {
  idle: 'outline',
  active: 'outline',
  done: 'secondary',
  error: 'destructive',
}

function relativeTime(iso?: string | null): string {
  if (!iso) return '-'
  const time = new Date(iso).getTime()
  if (Number.isNaN(time)) return '-'
  const ms = Date.now() - time
  if (ms < 1_000) return 'just now'
  if (ms < 60_000) return `${Math.round(ms / 1_000)}s ago`
  if (ms < 3_600_000) return `${Math.round(ms / 60_000)}m ago`
  return new Date(iso).toLocaleTimeString()
}

export default function AgentCard({ config, status, startedAt, completedAt, events, outputSummary }: AgentCardProps) {
  const accentStyle = ACCENT_STYLES[config.accent]

  const lastLog = useMemo(() => {
    if (events.length === 0) return 'Waiting for tasks.'
    const last = events[events.length - 1]
    const eventLabel = last.event.replace(/_/g, ' ').replace(/\./g, ' | ')
    const detail = summarizePayload(last)
    return detail ? `${eventLabel} - ${detail}` : eventLabel
  }, [events])

  return (
    <Card data-testid={`agent-card-${config.id}`} className={status === 'active' ? 'border-primary/30 shadow-sm shadow-primary/10' : undefined}>
      <CardHeader className="gap-4">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className={`flex h-11 w-11 items-center justify-center rounded-xl border text-sm font-semibold ${accentStyle}`}>
              {config.icon}
            </div>
            <div>
              <CardTitle className="text-base">{config.name}</CardTitle>
              <CardDescription className="mt-1 text-xs leading-5">{config.role}</CardDescription>
            </div>
          </div>
          <Badge variant={STATUS_VARIANT[status]}>{STATUS_LABEL[status]}</Badge>
        </div>
      </CardHeader>
      <CardContent className="flex flex-col gap-4 text-sm">
        <dl className="grid gap-3 sm:grid-cols-3">
          <div>
            <dt className="text-xs uppercase tracking-[0.16em] text-muted-foreground">Model</dt>
            <dd className="mt-1 font-medium text-foreground">{config.model}</dd>
          </div>
          <div>
            <dt className="text-xs uppercase tracking-[0.16em] text-muted-foreground">Started</dt>
            <dd className="mt-1 font-medium text-foreground">{relativeTime(startedAt)}</dd>
          </div>
          <div>
            <dt className="text-xs uppercase tracking-[0.16em] text-muted-foreground">Finished</dt>
            <dd className="mt-1 font-medium text-foreground">{relativeTime(completedAt)}</dd>
          </div>
        </dl>
        <div className="rounded-lg border bg-muted/20 p-3">
          <div className="text-xs uppercase tracking-[0.16em] text-muted-foreground">Latest log</div>
          <div className="mt-2 break-words font-mono text-xs text-foreground">{lastLog}</div>
        </div>
        {outputSummary ? (
          <div className="rounded-lg border bg-background p-3">
            <div className="text-xs uppercase tracking-[0.16em] text-muted-foreground">Output</div>
            <div className="mt-2 text-sm leading-6 text-foreground">{outputSummary}</div>
          </div>
        ) : null}
      </CardContent>
    </Card>
  )
}

function summarizePayload(event: JobEvent): string {
  const payload = event.payload
  if (!payload || typeof payload !== 'object') return ''
  const keys = Object.keys(payload as Record<string, unknown>)
  if (keys.length === 0) return ''
  const nice: Record<string, unknown> = {}
  for (const key of keys) {
    const value = (payload as Record<string, unknown>)[key]
    if (typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean') {
      nice[key] = value
    } else if (Array.isArray(value)) {
      nice[key] = `[${value.length} items]`
    } else {
      nice[key] = '{...}'
    }
  }
  return Object.entries(nice)
    .slice(0, 3)
    .map(([key, value]) => `${key}=${String(value).slice(0, 40)}`)
    .join(' | ')
}
