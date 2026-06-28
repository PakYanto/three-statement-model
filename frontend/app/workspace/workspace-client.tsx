"use client"

import Link from "next/link"
import { useRouter, useSearchParams } from "next/navigation"
import { FormEvent, startTransition, useCallback, useEffect, useMemo, useRef, useState } from "react"
import { AlertCircleIcon, DownloadIcon, PlayIcon, RefreshCcwIcon, SearchIcon } from "lucide-react"
import { toast } from "sonner"

import AgentCard, { AGENT_CONFIG, type AgentId } from "@/app/components/AgentCard"
import JobTimeline, { type JobEvent } from "@/app/components/JobTimeline"
import ModelViewer from "@/app/model"
import { MetricCard, PageShell, SectionCard } from "@/components/product/workbench-primitives"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyTitle } from "@/components/ui/empty"
import { Field, FieldDescription, FieldGroup, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { InputGroup, InputGroupAddon, InputGroupInput, InputGroupText } from "@/components/ui/input-group"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Select, SelectContent, SelectGroup, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle, SheetTrigger } from "@/components/ui/sheet"
import { Skeleton } from "@/components/ui/skeleton"
import { Spinner } from "@/components/ui/spinner"

type Status = "idle" | "queued" | "running" | "completed" | "completed_with_critical_issues" | "needs_review" | "failed"
type ModelPayload = Record<string, unknown>
type AssumptionKey = "revenue_growth" | "gross_margin" | "operating_margin" | "tax_rate" | "ocf_margin" | "capex_pct" | "cash_adjustment" | "debt_adjustment"
type Assumptions = Record<AssumptionKey, number>

type Summary = {
  ticker?: string | null
  company?: string | null
  version_label?: string
  status?: string
  calculation_integrity?: string
  decision_readiness?: string
  latest_year?: string | null
  forecast_year?: string | null
  key_metrics?: Record<string, number | null>
  forecast?: Record<string, unknown>
  top_issues?: Record<string, unknown>[]
  assumptions?: Partial<Assumptions>
  source_gap_count?: number
}

type State = {
  status: Status
  ticker: string
  years: number
  jobId?: string
  body?: ModelPayload
  summary?: Summary
  assumptions?: Assumptions
  defaultAssumptions?: Assumptions
  versions: string[]
  activeVersion: string
  error: string | null
  events: JobEvent[]
  applying: boolean
  modelLoading: boolean
  versionLoading: boolean
}

type AgentView = {
  status: "idle" | "active" | "done" | "error"
  startedAt: string | null
  completedAt: string | null
  events: JobEvent[]
  outputSummary: string | null
}

const DEFAULT_API_BASE_URL = "http://127.0.0.1:8000"
const TICKER_PATTERN = /^[A-Z.-]{1,10}$/

const initialAssumptions: Assumptions = {
  revenue_growth: 0.05,
  gross_margin: 0.35,
  operating_margin: 0.2,
  tax_rate: 0.21,
  ocf_margin: 0.2,
  capex_pct: 0.05,
  cash_adjustment: 0,
  debt_adjustment: 0,
}

const initialState: State = {
  status: "idle",
  ticker: "",
  years: 5,
  error: null,
  events: [],
  versions: [],
  activeVersion: "base_model",
  applying: false,
  modelLoading: false,
  versionLoading: false,
}

const assumptionFields: { key: AssumptionKey; label: string; type: "pct" | "number" }[] = [
  { key: "revenue_growth", label: "Revenue growth", type: "pct" },
  { key: "gross_margin", label: "Gross margin", type: "pct" },
  { key: "operating_margin", label: "Operating margin", type: "pct" },
  { key: "tax_rate", label: "Tax rate", type: "pct" },
  { key: "ocf_margin", label: "OCF margin", type: "pct" },
  { key: "capex_pct", label: "Capex % revenue", type: "pct" },
  { key: "cash_adjustment", label: "Cash adjustment", type: "number" },
  { key: "debt_adjustment", label: "Debt adjustment", type: "number" },
]

const apiBase = () => process.env.NEXT_PUBLIC_API_BASE_URL || DEFAULT_API_BASE_URL
const isObject = (value: unknown): value is Record<string, unknown> => typeof value === "object" && value !== null
const isJobEvent = (value: unknown): value is JobEvent => isObject(value) && typeof value.id === "number" && typeof value.event === "string" && typeof value.created_at === "string" && isObject(value.payload)
const fmt = (value: unknown) => typeof value !== "number" || Number.isNaN(value) ? "-" : Math.abs(value) >= 1e9 ? `${(value / 1e9).toFixed(1)}B` : Math.abs(value) >= 1e6 ? `${(value / 1e6).toFixed(1)}M` : Math.abs(value) >= 1e3 ? `${(value / 1e3).toFixed(1)}K` : value.toFixed(1)
const pct = (value: number) => (value * 100).toFixed(1)
const queryHref = (ticker: string, years: number, autostart = false) => {
  const params = new URLSearchParams()
  if (ticker) params.set("ticker", ticker)
  params.set("years", String(years))
  if (autostart) params.set("autostart", "1")
  return `/workspace?${params.toString()}`
}

function toAssumptions(value: unknown): Assumptions {
  if (!isObject(value)) return initialAssumptions
  return {
    revenue_growth: typeof value.revenue_growth === "number" ? value.revenue_growth : initialAssumptions.revenue_growth,
    gross_margin: typeof value.gross_margin === "number" ? value.gross_margin : initialAssumptions.gross_margin,
    operating_margin: typeof value.operating_margin === "number" ? value.operating_margin : initialAssumptions.operating_margin,
    tax_rate: typeof value.tax_rate === "number" ? value.tax_rate : initialAssumptions.tax_rate,
    ocf_margin: typeof value.ocf_margin === "number" ? value.ocf_margin : initialAssumptions.ocf_margin,
    capex_pct: typeof value.capex_pct === "number" ? value.capex_pct : initialAssumptions.capex_pct,
    cash_adjustment: typeof value.cash_adjustment === "number" ? value.cash_adjustment : initialAssumptions.cash_adjustment,
    debt_adjustment: typeof value.debt_adjustment === "number" ? value.debt_adjustment : initialAssumptions.debt_adjustment,
  }
}

function buildOutputSummary(evt: JobEvent): string | null {
  const payload = evt.payload as Record<string, unknown>
  if (evt.event.endsWith(".failed") || evt.event.endsWith(".crashed")) return typeof payload.error === "string" ? payload.error : "Step failed."
  if (evt.event === "qc.completed") return `checks: ${payload.verdict === "CRITICAL_ISSUES" ? "critical issues" : String(payload.verdict ?? "unknown")}`
  return null
}

function freshAgentView(): AgentView {
  return { status: "idle", startedAt: null, completedAt: null, events: [], outputSummary: null }
}

function deriveAgentViews(events: JobEvent[]): Record<AgentId, AgentView> {
  const views: Record<AgentId, AgentView> = { data: freshAgentView(), modeling: freshAgentView(), qc: freshAgentView(), orchestrator: freshAgentView() }
  const failView = (view: AgentView, evt: JobEvent) => {
    view.status = "error"
    view.completedAt = evt.created_at
    view.events.push(evt)
    const summary = buildOutputSummary(evt)
    if (summary) view.outputSummary = summary
  }
  const attachReasoning = (view: AgentView, evt: JobEvent) => {
    view.events.push(evt)
    const payload = evt.payload as Record<string, unknown>
    const summary = typeof payload.summary === "string" ? payload.summary : null
    if (summary) view.outputSummary = payload.mock === true ? `offline fallback: ${summary.slice(0, 180)}` : summary.slice(0, 180)
  }
  for (const evt of events) {
    if (evt.event === "data_worker.started") { views.data.status = "active"; views.data.startedAt = evt.created_at; views.data.events.push(evt) }
    else if (evt.event === "data_worker.completed") { views.data.status = "done"; views.data.completedAt = evt.created_at; views.data.events.push(evt) }
    else if (evt.event === "data_worker.failed" || evt.event === "data_agent.crashed") failView(views.data, evt)
    else if (evt.event.startsWith("data_agent.reasoning_completed")) attachReasoning(views.data, evt)
    else if (evt.event === "modeling_worker.started") { views.modeling.status = "active"; views.modeling.startedAt = evt.created_at; views.modeling.events.push(evt) }
    else if (evt.event === "modeling_worker.completed") { views.modeling.status = "done"; views.modeling.completedAt = evt.created_at; views.modeling.events.push(evt) }
    else if (evt.event === "modeling_worker.failed" || evt.event === "modeling_agent.crashed") failView(views.modeling, evt)
    else if (evt.event.startsWith("modeling_agent.reasoning_completed")) attachReasoning(views.modeling, evt)
    else if (evt.event === "qc.completed") { views.qc.status = "done"; views.qc.startedAt = views.qc.startedAt ?? evt.created_at; views.qc.completedAt = evt.created_at; views.qc.events.push(evt); const summary = buildOutputSummary(evt); if (summary) views.qc.outputSummary = summary }
    else if (evt.event === "qc_worker.failed" || evt.event === "qc_agent.crashed") failView(views.qc, evt)
    else if (evt.event.startsWith("qc_agent.reasoning_completed")) attachReasoning(views.qc, evt)
    else if (evt.event === "orchestrator.started") { views.orchestrator.status = "active"; views.orchestrator.startedAt = evt.created_at; views.orchestrator.events.push(evt) }
    else if (evt.event === "orchestrator.completed") { views.orchestrator.status = "done"; views.orchestrator.completedAt = evt.created_at; views.orchestrator.events.push(evt) }
    else if (evt.event === "orchestrator.reasoning_completed") attachReasoning(views.orchestrator, evt)
    else if (evt.event === "orchestrator.crashed" || evt.event === "orchestrator.failed") failView(views.orchestrator, evt)
  }
  return views
}
function friendlyError(raw: string): string {
  const lower = raw.toLowerCase()
  if (lower.includes("historicals must contain fiscal_years") || lower.includes("fiscal_years")) return "No annual filing history was available for this ticker. Try AAPL, MSFT, NVDA, or TSLA."
  if (lower.includes("not found") || lower.includes("unknown")) return "This ticker could not be matched to a usable SEC company profile."
  if (lower.includes("timed out") || lower.includes("timeout")) return "The filing request timed out. Try again in a moment."
  return "The model could not be built. Open the internal run trace if you need the raw failure trail."
}

const aiStatus = (events: JobEvent[]) => {
  const reasoning = events.filter((event) => event.event.endsWith("reasoning_completed"))
  if (!reasoning.length) return "AI review not used in this run yet."
  return reasoning.some((event) => event.payload.mock === true) ? "AI review offline; deterministic fallback used." : "AI-assisted review active."
}

const statusBadgeVariant = (status?: string) => {
  const lower = String(status ?? "").toLowerCase()
  return lower.includes("ready") ? "secondary" as const : lower.includes("diagnostic") || lower.includes("failed") ? "destructive" as const : "outline" as const
}

const integrityBadgeVariant = (status?: string) => {
  const lower = String(status ?? "").toLowerCase()
  return lower.includes("pass") || lower.includes("ready") ? "secondary" as const : lower.includes("fail") || lower.includes("critical") ? "destructive" as const : "outline" as const
}

function SummaryPanel({ summary }: { summary?: Summary }) {
  if (!summary) return null
  const metrics = summary.key_metrics ?? {}
  const issues = Array.isArray(summary.top_issues) ? summary.top_issues.slice(0, 3) : []
  const forecast = isObject(summary.forecast) ? summary.forecast : {}

  return (
    <SectionCard
      title="Executive summary"
      description={`${summary.ticker ?? "Ticker"}${summary.company ? ` | ${summary.company}` : ""}${summary.latest_year ? ` | latest FY ${summary.latest_year}` : ""}`}
      actions={
        <>
          <Badge variant={statusBadgeVariant(summary.status)}>{summary.status ?? "pending"}</Badge>
          <Badge variant={integrityBadgeVariant(summary.calculation_integrity)}>{summary.calculation_integrity ?? "unknown"}</Badge>
        </>
      }
    >
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
        <MetricCard label="Revenue" value={fmt(metrics.revenue)} />
        <MetricCard label="Net income" value={fmt(metrics.net_income)} />
        <MetricCard label="Cash" value={fmt(metrics.cash)} />
        <MetricCard label="Debt" value={fmt(metrics.debt)} />
        <MetricCard label="FCF" value={fmt(metrics.free_cash_flow)} />
      </div>
      {Object.keys(forecast).length > 0 ? (
        <div className="grid gap-3 md:grid-cols-3">
          <MetricCard label="Forecast year" value={String(forecast.year ?? summary.forecast_year ?? "-")} />
          <MetricCard label="Forecast revenue" value={fmt(forecast.revenue)} />
          <MetricCard label="Forecast FCF" value={fmt(forecast.free_cash_flow)} />
        </div>
      ) : null}
      {issues.length > 0 ? (
        <Alert>
          <AlertCircleIcon data-icon="inline-start" />
          <AlertTitle>Top review items</AlertTitle>
          <AlertDescription>
            <ul className="mt-2 flex list-disc flex-col gap-1 pl-5">
              {issues.map((issue) => <li key={String(issue.id ?? issue.label)}>{String(issue.label ?? issue.id)}: {String(issue.status ?? "review")}</li>)}
            </ul>
          </AlertDescription>
        </Alert>
      ) : null}
    </SectionCard>
  )
}

function AssumptionPanel({ assumptions, onChange, onApply, onReset, applying }: { assumptions: Assumptions; onChange: (next: Assumptions) => void; onApply: () => void; onReset: () => void; applying: boolean }) {
  return (
    <SectionCard title="Assumptions" description="Actuals stay locked. Changes create a new model version." contentClassName="gap-5">
      <FieldGroup>
        {assumptionFields.map((field) => {
          const raw = assumptions[field.key]
          const value = field.type === "pct" ? pct(raw) : String(raw)
          return (
            <Field key={field.key}>
              <FieldLabel htmlFor={field.key}>{field.label}</FieldLabel>
              {field.type === "pct" ? (
                <InputGroup>
                  <InputGroupInput id={field.key} type="number" step="0.1" value={value} onChange={(event) => { const next = Number(event.target.value); onChange({ ...assumptions, [field.key]: Number.isFinite(next) ? next / 100 : 0 }) }} />
                  <InputGroupAddon align="inline-end"><InputGroupText>%</InputGroupText></InputGroupAddon>
                </InputGroup>
              ) : (
                <Input id={field.key} type="number" step="1000000" value={value} onChange={(event) => { const next = Number(event.target.value); onChange({ ...assumptions, [field.key]: Number.isFinite(next) ? next : 0 }) }} />
              )}
            </Field>
          )
        })}
      </FieldGroup>
      <div className="flex flex-wrap gap-2">
        <Button onClick={onApply} disabled={applying}>
          {applying ? <Spinner /> : <RefreshCcwIcon data-icon="inline-start" />}
          Apply assumptions
        </Button>
        <Button variant="outline" onClick={onReset}>Reset</Button>
      </div>
    </SectionCard>
  )
}

function WorkspaceEmptyState() {
  return (
    <SectionCard contentClassName="gap-0">
      <Empty className="border px-6 py-12">
        <EmptyHeader>
          <EmptyTitle>Ready for a new model</EmptyTitle>
          <EmptyDescription>Start from the landing page, pick a ticker and horizon, then the workbench will build automatically.</EmptyDescription>
        </EmptyHeader>
        <EmptyContent>
          <Button asChild>
            <Link href="/">
              <SearchIcon data-icon="inline-start" />
              Go to landing page
            </Link>
          </Button>
        </EmptyContent>
      </Empty>
    </SectionCard>
  )
}

function WorkspaceLoadingState({ ticker }: { ticker: string }) {
  return (
    <div className="flex flex-col gap-6">
      <SectionCard title={`Building ${ticker || "model"}`} description="Reading filings, assembling statements, then running QC checks.">
        <div className="grid gap-3 md:grid-cols-3">
          <Skeleton className="h-24 rounded-xl" />
          <Skeleton className="h-24 rounded-xl" />
          <Skeleton className="h-24 rounded-xl" />
        </div>
      </SectionCard>
      <SectionCard title="Executive summary" description="Summary panels will populate as soon as the model finishes loading.">
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
          {Array.from({ length: 5 }).map((_, index) => <Skeleton key={index} className="h-28 rounded-xl" />)}
        </div>
      </SectionCard>
      <SectionCard title="Statements" description="Statement tables will appear once the result is ready.">
        <Skeleton className="h-80 rounded-xl" />
      </SectionCard>
    </div>
  )
}

export function WorkspaceClient() {
  const router = useRouter()
  const searchParams = useSearchParams()
  const [state, setState] = useState<State>(initialState)
  const [traceOpen, setTraceOpen] = useState(false)
  const [downloading, setDownloading] = useState(false)
  const [touched, setTouched] = useState({ ticker: false, years: false })
  const eventSourceRef = useRef<EventSource | null>(null)
  const autostartAttemptedRef = useRef(false)

  const queryTicker = (searchParams.get("ticker") ?? "").trim().toUpperCase()
  const queryYears = Math.max(1, Math.min(10, Number(searchParams.get("years") ?? "5") || 5))
  const autostart = searchParams.get("autostart") === "1"
  const agentViews = useMemo(() => deriveAgentViews(state.events), [state.events])
  const normalizedTicker = state.ticker.trim().toUpperCase()
  const tickerValid = TICKER_PATTERN.test(normalizedTicker)
  const yearsValid = Number.isFinite(state.years) && state.years >= 1 && state.years <= 10
  const formValid = tickerValid && yearsValid
  const terminal = state.status === "completed" || state.status === "completed_with_critical_issues" || state.status === "needs_review"
  const showEmptyState = !queryTicker && !state.ticker && !state.summary && !state.body && state.status === "idle"
  const showLoading = state.status === "queued" || state.status === "running" || (terminal && state.modelLoading && !state.summary)
  const forecast = isObject(state.summary?.forecast) ? state.summary?.forecast as Record<string, unknown> : null
  const executiveTitle = state.summary?.company ? `${state.summary.ticker} | ${state.summary.company}` : normalizedTicker ? `${normalizedTicker} | analyst workbench` : "Filing-backed analyst workbench"
  const statusMessage = terminal ? `${state.summary?.status ?? state.status}.` : state.status === "running" || state.status === "queued" ? `Building ${normalizedTicker || "model"}.` : showEmptyState ? "Workspace idle." : "Workspace ready."
  const tickerError = touched.ticker && !tickerValid ? "Use 1-10 uppercase ticker characters. Dots and hyphens are allowed." : null
  const yearsError = touched.years && !yearsValid ? "Forecast horizon must stay between 1 and 10 years." : null
  useEffect(() => () => { eventSourceRef.current?.close() }, [])

  useEffect(() => {
    if (state.jobId || state.status !== "idle") return
    setState((current) => current.ticker === (queryTicker || current.ticker) && current.years === (queryYears || current.years) ? current : { ...current, ticker: queryTicker || current.ticker, years: queryYears || current.years })
  }, [queryTicker, queryYears, state.jobId, state.status])

  const loadModelData = useCallback(async (jobId: string, version?: string, options?: { silentToast?: boolean; mode?: "default" | "version" }) => {
    setState((current) => ({ ...current, modelLoading: true, versionLoading: options?.mode === "version" }))
    try {
      const base = apiBase()
      const suffix = version ? `?version=${encodeURIComponent(version)}` : ""
      const responses = await Promise.all([
        fetch(`${base}/api/models/${jobId}${suffix}`),
        fetch(`${base}/models/${jobId}/summary${suffix}`),
        fetch(`${base}/models/${jobId}/assumptions${suffix}`),
        fetch(`${base}/models/${jobId}/versions`),
      ])
      const jsons = await Promise.all(responses.map(async (response) => {
        const payload = await response.json().catch(() => null)
        if (!response.ok) throw new Error(isObject(payload) && typeof payload.detail === "string" ? payload.detail : "Request failed")
        return payload
      }))
      const [modelJson, summaryJson, assumptionsJson, versionsJson] = jsons
      const versionLabels = isObject(versionsJson) && Array.isArray(versionsJson.versions)
        ? versionsJson.versions.map((item: unknown) => isObject(item) ? String(item.version_label) : "").filter(Boolean)
        : []
      setState((current) => ({
        ...current,
        body: isObject(modelJson) ? modelJson : current.body,
        summary: isObject(summaryJson) ? summaryJson as Summary : current.summary,
        assumptions: toAssumptions(isObject(assumptionsJson) ? assumptionsJson.assumptions : null),
        defaultAssumptions: toAssumptions(isObject(assumptionsJson) ? assumptionsJson.defaults : null),
        versions: versionLabels,
        activeVersion: version || (isObject(summaryJson) && typeof summaryJson.version_label === "string" ? summaryJson.version_label : current.activeVersion),
        error: null,
      }))
    } catch (error) {
      const message = error instanceof Error ? error.message : "Model data could not be loaded"
      setState((current) => ({ ...current, error: message }))
      if (!options?.silentToast) {
        toast.error(options?.mode === "version" ? "Version could not be loaded." : "Model data could not be loaded.", {
          description: friendlyError(message),
        })
      }
      throw error
    } finally {
      setState((current) => ({ ...current, modelLoading: false, versionLoading: false }))
    }
  }, [])

  const startBuild = useCallback(async (nextTickerArg?: string, nextYearsArg?: number) => {
    const nextTicker = (nextTickerArg ?? normalizedTicker).trim().toUpperCase()
    const nextYears = Math.max(1, Math.min(10, Number(nextYearsArg ?? state.years) || 5))
    if (!TICKER_PATTERN.test(nextTicker)) {
      setState((prev) => ({ ...prev, error: "Ticker is required." }))
      return
    }
    eventSourceRef.current?.close()
    startTransition(() => router.replace(queryHref(nextTicker, nextYears, false)))
    setState({ ...initialState, ticker: nextTicker, years: nextYears, status: "queued" })
    try {
      const response = await fetch(`${apiBase()}/jobs`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ ticker: nextTicker, years: nextYears }),
      })
      const dispatch = await response.json().catch(() => null)
      if (!response.ok || !isObject(dispatch) || typeof dispatch.job_id !== "string") {
        const detail = isObject(dispatch) && typeof dispatch.detail === "string" ? dispatch.detail : "Request failed"
        setState((prev) => ({ ...prev, status: "failed", error: detail }))
        toast.error("Model build failed.", { description: friendlyError(detail) })
        return
      }
      const jobId = dispatch.job_id
      setState((prev) => ({ ...prev, jobId, status: "queued" }))
      const streamPath = typeof dispatch.stream_url === "string" ? dispatch.stream_url : `/jobs/${jobId}/stream`
      const source = new EventSource(`${apiBase()}${streamPath}`)
      eventSourceRef.current = source
      const handler = (rawEvent: MessageEvent) => {
        let parsed: unknown
        try { parsed = JSON.parse(rawEvent.data) } catch { return }
        if (!isJobEvent(parsed)) return
        setState((prev) => {
          const events = prev.events.some((event) => event.id === parsed.id) ? prev.events : [...prev.events, parsed]
          const next: State = { ...prev, events }
          if (parsed.event.endsWith(".started")) next.status = "running"
          if (parsed.event === "orchestrator.completed") {
            const payload = parsed.payload as Record<string, unknown>
            next.status = payload.status === "completed_with_critical_issues" ? "completed_with_critical_issues" : payload.verdict === "PASS" ? "completed" : "completed_with_critical_issues"
          }
          if (parsed.event === "orchestrator.failed" || parsed.event === "orchestrator.crashed") {
            next.status = "failed"
            next.error = typeof parsed.payload.error === "string" ? parsed.payload.error : "Model could not be built"
          }
          return next
        })
      }
      ;["queued", "orchestrator.started", "orchestrator.reasoning_completed", "data_worker.started", "data_worker.completed", "data_worker.failed", "data_agent.crashed", "data_agent.reasoning_completed", "modeling_worker.started", "modeling_worker.completed", "modeling_worker.failed", "modeling_agent.crashed", "modeling_agent.reasoning_completed", "qc.completed", "qc_worker.failed", "qc_agent.crashed", "qc_agent.reasoning_completed", "orchestrator.completed", "orchestrator.failed", "orchestrator.crashed"].forEach((evt) => source.addEventListener(evt, handler as EventListener))
      source.onmessage = handler
      const unwatch = setInterval(() => {
        setState((prev) => {
          if (prev.status === "completed" || prev.status === "completed_with_critical_issues" || prev.status === "needs_review") {
            clearInterval(unwatch)
            queueMicrotask(async () => {
              try { await loadModelData(jobId, undefined, { silentToast: true }) }
              catch (err) {
                const message = err instanceof Error ? err.message : "Model fetch failed"
                setState((current) => ({ ...current, error: message }))
              } finally {
                source.close()
                if (eventSourceRef.current === source) eventSourceRef.current = null
              }
            })
          }
          if (prev.status === "failed") {
            clearInterval(unwatch)
            source.close()
            if (eventSourceRef.current === source) eventSourceRef.current = null
          }
          return prev
        })
      }, 250)
    } catch (error) {
      const message = error instanceof Error ? error.message : "Network error"
      setState((prev) => ({ ...prev, status: "failed", error: message }))
      toast.error("Model build failed.", { description: friendlyError(message) })
    }
  }, [loadModelData, normalizedTicker, router, state.years])

  useEffect(() => {
    if (!autostart || !queryTicker || autostartAttemptedRef.current) return
    autostartAttemptedRef.current = true
    void startBuild(queryTicker, queryYears)
  }, [autostart, queryTicker, queryYears, startBuild])

  async function applyAssumptions() {
    if (!state.jobId || !state.assumptions) return
    setState((prev) => ({ ...prev, applying: true }))
    try {
      const response = await fetch(`${apiBase()}/models/${state.jobId}/recalculate`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(state.assumptions),
      })
      const payload = await response.json().catch(() => null)
      if (!response.ok || !isObject(payload) || typeof payload.version_label !== "string") {
        throw new Error(isObject(payload) && typeof payload.detail === "string" ? payload.detail : "Recalculate failed")
      }
      await loadModelData(state.jobId, payload.version_label, { silentToast: true })
    } catch (error) {
      const message = error instanceof Error ? error.message : "Recalculate failed"
      setState((prev) => ({ ...prev, error: message }))
      toast.error("Assumptions could not be applied.", { description: friendlyError(message) })
    } finally {
      setState((prev) => ({ ...prev, applying: false }))
    }
  }

  async function handleVersionChange(version: string) {
    if (!state.jobId || version === state.activeVersion) return
    try {
      await loadModelData(state.jobId, version, { mode: "version" })
    } catch {}
  }

  async function downloadWorkbook() {
    if (!state.jobId) return
    setDownloading(true)
    try {
      const response = await fetch(`${apiBase()}/api/models/${state.jobId}/download?version=${encodeURIComponent(state.activeVersion)}`)
      if (!response.ok) throw new Error(`Download failed (${response.status})`)
      const blob = await response.blob()
      const disposition = response.headers.get("Content-Disposition")
      const filenameMatch = disposition?.match(/filename="?([^\"]+)"?/) ?? null
      const filename = filenameMatch?.[1] ?? `model_${state.jobId}_${state.activeVersion}.xlsx`
      const url = URL.createObjectURL(blob)
      const link = document.createElement("a")
      link.href = url
      link.download = filename
      document.body.appendChild(link)
      link.click()
      link.remove()
      URL.revokeObjectURL(url)
    } catch (error) {
      const message = error instanceof Error ? error.message : "Workbook download failed"
      toast.error("Workbook download failed.", { description: message })
    } finally {
      setDownloading(false)
    }
  }
  return (
    <PageShell>
      <p className="sr-only" role="status" aria-live="polite">{statusMessage}</p>
      <SectionCard
        title={executiveTitle}
        description={state.summary?.company ? `Forecast horizon ${state.years} years${state.summary.latest_year ? ` | latest FY ${state.summary.latest_year}` : ""}` : "Build the model, review core outputs, adjust assumptions, and export the workbook."}
        actions={
          <>
            {terminal && state.jobId ? <Button variant="outline" onClick={downloadWorkbook} disabled={downloading}>{downloading ? <Spinner /> : <DownloadIcon data-icon="inline-start" />}Download workbook</Button> : null}
            <Sheet open={traceOpen} onOpenChange={setTraceOpen}>
              <SheetTrigger asChild>
                <Button variant="outline" size="sm" disabled={!state.events.length && !state.jobId}>View internal run trace</Button>
              </SheetTrigger>
              <SheetContent side="right" className="w-full sm:max-w-2xl">
                <SheetHeader className="border-b">
                  <SheetTitle>Internal run trace</SheetTitle>
                  <SheetDescription>Agent activity, event timeline, and pipeline trace stay out of the banker-facing default view.</SheetDescription>
                </SheetHeader>
                <ScrollArea className="flex-1">
                  <div className="flex flex-col gap-6 p-4">
                    <Alert>
                      <AlertTitle>AI review status</AlertTitle>
                      <AlertDescription>{aiStatus(state.events)}</AlertDescription>
                    </Alert>
                    <div className="grid gap-4 md:grid-cols-2">
                      {(["orchestrator", "data", "modeling", "qc"] as const).map((id) => (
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
                    <JobTimeline events={state.events} status={state.status} ticker={normalizedTicker || queryTicker || "pending"} jobId={state.jobId} />
                  </div>
                </ScrollArea>
              </SheetContent>
            </Sheet>
          </>
        }
      >
        <div className="flex flex-wrap gap-2">
          <Badge variant={statusBadgeVariant(state.summary?.status ?? state.status)}>{state.summary?.status ?? state.status.replace(/_/g, " ")}</Badge>
          <Badge variant={integrityBadgeVariant(state.summary?.calculation_integrity)}>{state.summary?.calculation_integrity ?? "pending"}</Badge>
          {state.summary?.decision_readiness ? <Badge variant={integrityBadgeVariant(state.summary.decision_readiness)}>{state.summary.decision_readiness}</Badge> : null}
        </div>
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-5">
          <MetricCard label="Ticker" value={(state.summary?.ticker ?? normalizedTicker) || "-"} />
          <MetricCard label="Forecast horizon" value={`${state.years} years`} />
          <MetricCard label="Latest FY" value={String(state.summary?.latest_year ?? "-")} />
          <MetricCard label="Forecast year" value={String((forecast?.year as string | undefined) ?? state.summary?.forecast_year ?? "-")} />
          <MetricCard label="Active version" value={state.activeVersion} />
        </div>
        {forecast ? (
          <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
            <MetricCard label="Forecast revenue" value={fmt(forecast.revenue)} />
            <MetricCard label="Forecast FCF" value={fmt(forecast.free_cash_flow)} />
            <MetricCard label="Forecast ending cash" value={fmt(forecast.ending_cash)} />
          </div>
        ) : null}
        {terminal && state.versions.length > 0 ? (
          <Field className="max-w-64">
            <FieldLabel htmlFor="model-version">Model version</FieldLabel>
            <Select value={state.activeVersion} onValueChange={handleVersionChange} disabled={state.versionLoading}>
              <SelectTrigger id="model-version" aria-label="Model version">
                <SelectValue placeholder="Select version" />
              </SelectTrigger>
              <SelectContent>
                <SelectGroup>
                  {state.versions.map((version) => <SelectItem key={version} value={version}>{version}</SelectItem>)}
                </SelectGroup>
              </SelectContent>
            </Select>
            {state.versionLoading ? <FieldDescription>Loading selected version...</FieldDescription> : null}
          </Field>
        ) : null}
      </SectionCard>

      <section className="grid gap-6 xl:grid-cols-[19rem_minmax(0,1fr)]">
        <aside className="flex flex-col gap-6">
          <SectionCard title="Build parameters" description="Keep the first action simple: ticker, horizon, then open the model." contentClassName="gap-5">
            <form className="flex flex-col gap-5" onSubmit={(event: FormEvent<HTMLFormElement>) => { event.preventDefault(); setTouched({ ticker: true, years: true }); if (!formValid) return; void startBuild() }}>
              <FieldGroup>
                <Field data-invalid={!!tickerError || undefined}>
                  <FieldLabel htmlFor="workspace-ticker">Ticker</FieldLabel>
                  <Input id="workspace-ticker" value={state.ticker} onBlur={() => setTouched((current) => ({ ...current, ticker: true }))} onChange={(event) => setState((prev) => ({ ...prev, ticker: event.target.value.toUpperCase() }))} placeholder="e.g., AAPL" maxLength={10} aria-invalid={!!tickerError} />
                  {tickerError ? <FieldDescription>{tickerError}</FieldDescription> : null}
                </Field>
                <Field data-invalid={!!yearsError || undefined}>
                  <FieldLabel htmlFor="workspace-years">Forecast horizon</FieldLabel>
                  <InputGroup>
                    <InputGroupInput id="workspace-years" type="number" min={1} max={10} value={state.years} onBlur={() => setTouched((current) => ({ ...current, years: true }))} onChange={(event) => setState((prev) => ({ ...prev, years: Math.max(1, Math.min(10, Number(event.target.value) || 1)) }))} aria-invalid={!!yearsError} />
                    <InputGroupAddon align="inline-end"><InputGroupText>years</InputGroupText></InputGroupAddon>
                  </InputGroup>
                  {yearsError ? <FieldDescription>{yearsError}</FieldDescription> : <FieldDescription>Horizon maps directly to the backend `years` input.</FieldDescription>}
                </Field>
              </FieldGroup>
              <div className="flex flex-col gap-2">
                <Button type="submit" disabled={!formValid || state.status === "queued" || state.status === "running"}>
                  {state.status === "queued" || state.status === "running" ? <Spinner /> : terminal ? <RefreshCcwIcon data-icon="inline-start" /> : <PlayIcon data-icon="inline-start" />}
                  {state.status === "queued" || state.status === "running" ? "Building model..." : terminal ? "Rebuild model" : "Open workbench"}
                </Button>
                <Button variant="outline" type="button" asChild>
                  <Link href="/">
                    <SearchIcon data-icon="inline-start" />
                    New model
                  </Link>
                </Button>
              </div>
            </form>
          </SectionCard>
          {state.assumptions ? <AssumptionPanel assumptions={state.assumptions} onChange={(next) => setState((prev) => ({ ...prev, assumptions: next }))} onApply={applyAssumptions} onReset={() => setState((prev) => ({ ...prev, assumptions: prev.defaultAssumptions ?? initialAssumptions }))} applying={state.applying} /> : null}
        </aside>
        <section className="flex min-w-0 flex-col gap-6">
          {showEmptyState ? <WorkspaceEmptyState /> : null}
          {state.status === "failed" && state.error ? <Alert variant="destructive"><AlertCircleIcon data-icon="inline-start" /><AlertTitle>Build failed</AlertTitle><AlertDescription>{friendlyError(state.error)}</AlertDescription></Alert> : null}
          {showLoading ? <WorkspaceLoadingState ticker={normalizedTicker || queryTicker} /> : null}
          {!showLoading ? <SummaryPanel summary={state.summary} /> : null}
          {!showLoading && state.body ? <ModelViewer initial={{ ok: true, body: state.body, paramsJobId: state.jobId }} /> : null}
        </section>
      </section>
    </PageShell>
  )
}




