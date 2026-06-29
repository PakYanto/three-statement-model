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

type Status = "idle" | "checking_backend" | "queued" | "running" | "ready" | "failed" | "service_unavailable"
type FailureCode = "service_unavailable" | "network_error" | "ticker_not_found" | "source_timeout" | "unknown_failure"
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

type PublicFailure = {
  errorCode: FailureCode
  userMessage: string
  retryable: boolean
  source: string
  detail: string | null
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
  failure: PublicFailure | null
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
  failure: null,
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
type FailurePayload = {
  error_code?: unknown
  user_message?: unknown
  retryable?: unknown
  source?: unknown
  detail?: unknown
  error?: unknown
  message?: unknown
}

function failurePayload(value: unknown): FailurePayload | null {
  if (!isObject(value)) return null
  if (isObject(value.detail)) return value.detail as FailurePayload
  return value as FailurePayload
}

function classifyFailureCode(raw: string, status?: number): FailureCode {
  const lower = raw.toLowerCase()
  if (status !== undefined && status >= 500) return "service_unavailable"
  if (lower.includes("failed to fetch") || lower.includes("network error") || lower.includes("network request failed")) return "network_error"
  if (lower.includes("timed out") || lower.includes("timeout")) return "source_timeout"
  if (lower.includes("ticker not found") || lower.includes("could not be matched") || lower.includes("no annual filing history") || lower.includes("fiscal_years")) return "ticker_not_found"
  return "unknown_failure"
}

function normalizeFailure({ payload, raw, status, source }: { payload?: unknown; raw?: string | null; status?: number; source?: string }): PublicFailure {
  const parsed = failurePayload(payload)
  const detail = [
    typeof parsed?.detail === "string" ? parsed.detail : null,
    typeof parsed?.error === "string" ? parsed.error : null,
    typeof parsed?.message === "string" ? parsed.message : null,
    raw ?? null,
  ].find(Boolean) ?? null
  const errorCode = typeof parsed?.error_code === "string" ? parsed.error_code as FailureCode : classifyFailureCode(detail ?? "", status)
  const defaultMessage = errorCode === "service_unavailable"
    ? "The model service is unavailable right now. Try the build again in a moment."
    : errorCode === "network_error"
      ? "We could not reach the model service. Check the connection and try again."
      : errorCode === "ticker_not_found"
        ? "We could not find a usable SEC filing profile for this ticker. Edit the inputs and try another ticker."
        : errorCode === "source_timeout"
          ? "The filing source took too long to respond. Try the build again."
          : "The model could not be built for this input. Try the build again or adjust the ticker."
  return {
    errorCode,
    userMessage: typeof parsed?.user_message === "string" ? parsed.user_message : defaultMessage,
    retryable: typeof parsed?.retryable === "boolean" ? parsed.retryable : errorCode !== "ticker_not_found",
    source: typeof parsed?.source === "string" ? parsed.source : source ?? "backend",
    detail,
  }
}

function failureState(failure: PublicFailure): Extract<Status, "failed" | "service_unavailable"> {
  return failure.errorCode === "service_unavailable" || failure.errorCode === "network_error" ? "service_unavailable" : "failed"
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

function WorkspaceLoadingState({ ticker, status }: { ticker: string; status: Extract<Status, "checking_backend" | "queued" | "running"> }) {
  const title = status === "checking_backend" ? `Checking ${ticker || "model"} service` : `Building ${ticker || "model"}`
  const description = status === "checking_backend"
    ? "Verifying backend readiness before the build starts."
    : status === "queued"
      ? "Dispatching the build request and preparing the workspace."
      : "Reading filings, assembling statements, then running QC checks."

  return (
    <div className="flex flex-col gap-6">
      <SectionCard title={title} description={description}>
        <div className="grid gap-3 md:grid-cols-3">
          <Skeleton className="h-24 rounded-xl" />
          <Skeleton className="h-24 rounded-xl" />
          <Skeleton className="h-24 rounded-xl" />
        </div>
      </SectionCard>
      <SectionCard title="Executive summary" description="Summary panels will populate only after real model output is ready.">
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

function FailurePanel({
  failure,
  ticker,
  years,
  hasDiagnostics,
  onRetry,
  onEditInputs,
  onShowDiagnostics,
}: {
  failure: PublicFailure
  ticker: string
  years: number
  hasDiagnostics: boolean
  onRetry: () => void
  onEditInputs: () => void
  onShowDiagnostics: () => void
}) {
  const title = failure.errorCode === "service_unavailable" || failure.errorCode === "network_error" ? "Service unavailable" : "Build failed"
  const retryButton = (
    <Button type="button" onClick={onRetry} variant={failure.retryable ? "default" : "outline"}>
      <RefreshCcwIcon data-icon="inline-start" />
      Retry build
    </Button>
  )
  const editButton = (
    <Button type="button" onClick={onEditInputs} variant={failure.retryable ? "outline" : "default"}>
      <SearchIcon data-icon="inline-start" />
      Edit inputs
    </Button>
  )

  return (
    <Alert variant="destructive">
      <AlertCircleIcon data-icon="inline-start" />
      <AlertTitle>{title}</AlertTitle>
      <AlertDescription>
        <div className="flex flex-col gap-4">
          <p>{failure.userMessage}</p>
          <p className="text-sm">Inputs preserved: {ticker || "Ticker pending"} | {years} years.</p>
          <div className="flex flex-wrap gap-2">
            {failure.retryable ? retryButton : editButton}
            {failure.retryable ? editButton : retryButton}
            {hasDiagnostics ? <Button type="button" variant="outline" onClick={onShowDiagnostics}>View diagnostics</Button> : null}
          </div>
        </div>
      </AlertDescription>
    </Alert>
  )
}

export function WorkspaceClient() {
  const router = useRouter()
  const searchParams = useSearchParams()
  const queryTicker = (searchParams.get("ticker") ?? "").trim().toUpperCase()
  const queryYears = Math.max(1, Math.min(10, Number(searchParams.get("years") ?? "5") || 5))
  const [state, setState] = useState<State>(() => ({
    ...initialState,
    ticker: queryTicker,
    years: queryYears,
  }))
  const [traceOpen, setTraceOpen] = useState(false)
  const [downloading, setDownloading] = useState(false)
  const [touched, setTouched] = useState({ ticker: false, years: false })
  const eventSourceRef = useRef<EventSource | null>(null)
  const autostartAttemptedRef = useRef(false)

  const autostart = searchParams.get("autostart") === "1"
  const agentViews = useMemo(() => deriveAgentViews(state.events), [state.events])
  const normalizedTicker = state.ticker.trim().toUpperCase()
  const tickerValid = TICKER_PATTERN.test(normalizedTicker)
  const yearsValid = Number.isFinite(state.years) && state.years >= 1 && state.years <= 10
  const formValid = tickerValid && yearsValid
  const showEmptyState = !queryTicker && !state.ticker && !state.summary && !state.body && state.status === "idle"
  const showFailure = state.status === "failed" || state.status === "service_unavailable"
  const showLoading = state.status === "checking_backend" || state.status === "queued" || state.status === "running"
  const showReadyContent = state.status === "ready"
  const loadingStatus: Extract<Status, "checking_backend" | "queued" | "running"> = state.status === "checking_backend" || state.status === "queued" || state.status === "running" ? state.status : "running"
  const forecast = isObject(state.summary?.forecast) ? state.summary.forecast as Record<string, unknown> : null
  const executiveTitle = state.summary?.company ? `${state.summary.ticker} | ${state.summary.company}` : normalizedTicker ? `${normalizedTicker} | analyst workbench` : "Filing-backed analyst workbench"
  const statusMessage = state.status === "ready"
    ? `Workspace ready for ${normalizedTicker || "model"}.`
    : state.status === "checking_backend"
      ? `Checking backend availability for ${normalizedTicker || "model"}.`
      : state.status === "queued"
        ? `Preparing ${normalizedTicker || "model"} build.`
        : state.status === "running"
          ? `Building ${normalizedTicker || "model"}.`
          : state.status === "service_unavailable"
            ? `The model service is unavailable for ${normalizedTicker || "model"}.`
            : state.status === "failed"
              ? `The build failed for ${normalizedTicker || "model"}.`
              : "Workspace idle."
  const tickerError = touched.ticker && !tickerValid ? "Use 1-10 uppercase ticker characters. Dots and hyphens are allowed." : null
  const yearsError = touched.years && !yearsValid ? "Forecast horizon must stay between 1 and 10 years." : null
  const hasDiagnostics = state.events.length > 0

  const toPublicFailure = useCallback((error: unknown): PublicFailure => {
    if (isObject(error) && typeof error.errorCode === "string" && typeof error.userMessage === "string" && typeof error.retryable === "boolean") {
      return error as PublicFailure
    }
    if (error instanceof Error) return normalizeFailure({ raw: error.message })
    return normalizeFailure({ raw: "Unknown failure" })
  }, [])

  const statusLabel = useCallback((status: Status) => {
    if (status === "checking_backend") return "checking backend"
    if (status === "service_unavailable") return "service unavailable"
    return status.replace(/_/g, " ")
  }, [])

  const closeSource = useCallback((source?: EventSource | null) => {
    source?.close()
    if (!source || eventSourceRef.current === source) eventSourceRef.current = null
  }, [])

  useEffect(() => () => { closeSource(eventSourceRef.current) }, [closeSource])

  const focusBuildParameters = useCallback(() => {
    const target = document.getElementById("build-parameters")
    if (target) target.scrollIntoView({ behavior: "smooth", block: "start" })
  }, [])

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
        if (!response.ok) throw normalizeFailure({ payload, status: response.status, raw: isObject(payload) && typeof payload.detail === "string" ? payload.detail : null })
        return payload
      }))
      const [modelJson, summaryJson, assumptionsJson, versionsJson] = jsons
      const versionLabels = isObject(versionsJson) && Array.isArray(versionsJson.versions)
        ? versionsJson.versions.map((item: unknown) => isObject(item) ? String(item.version_label) : "").filter(Boolean)
        : []
      setState((current) => ({
        ...current,
        status: "ready",
        body: isObject(modelJson) ? modelJson : current.body,
        summary: isObject(summaryJson) ? summaryJson as Summary : current.summary,
        assumptions: toAssumptions(isObject(assumptionsJson) ? assumptionsJson.assumptions : null),
        defaultAssumptions: toAssumptions(isObject(assumptionsJson) ? assumptionsJson.defaults : null),
        versions: versionLabels,
        activeVersion: version || (isObject(summaryJson) && typeof summaryJson.version_label === "string" ? summaryJson.version_label : current.activeVersion),
        failure: null,
      }))
    } catch (error) {
      const failure = toPublicFailure(error)
      if (!options?.silentToast) {
        toast.error(options?.mode === "version" ? "Version could not be loaded." : "Model data could not be loaded.", {
          description: failure.userMessage,
        })
      }
      throw failure
    } finally {
      setState((current) => ({ ...current, modelLoading: false, versionLoading: false }))
    }
  }, [toPublicFailure])

  const finalizeBuild = useCallback(async (jobId: string, source: EventSource) => {
    try {
      for (let attempt = 0; attempt < 6; attempt += 1) {
        try {
          await loadModelData(jobId, undefined, { silentToast: true })
          return
        } catch (error) {
          const failure = toPublicFailure(error)
          if (attempt < 5 && failure.errorCode === "unknown_failure") {
            await new Promise((resolve) => window.setTimeout(resolve, 300))
            continue
          }
          setState((current) => ({ ...current, status: failureState(failure), failure }))
          return
        }
      }
    } finally {
      closeSource(source)
    }
  }, [closeSource, loadModelData, toPublicFailure])

  const checkBackendReadiness = useCallback(async () => {
    const controller = new AbortController()
    const timeout = window.setTimeout(() => controller.abort(), 8000)
    try {
      const response = await fetch(`${apiBase()}/health`, {
        cache: "no-store",
        signal: controller.signal,
      })
      const payload = await response.json().catch(() => null)
      if (!response.ok) throw normalizeFailure({ payload, status: response.status, raw: isObject(payload) && typeof payload.detail === "string" ? payload.detail : null, source: "health" })
    } catch (error) {
      throw toPublicFailure(error)
    } finally {
      window.clearTimeout(timeout)
    }
  }, [toPublicFailure])

  const startBuild = useCallback(async (nextTickerArg?: string, nextYearsArg?: number) => {
    const nextTicker = (nextTickerArg ?? normalizedTicker).trim().toUpperCase()
    const nextYears = Math.max(1, Math.min(10, Number(nextYearsArg ?? state.years) || 5))
    if (!TICKER_PATTERN.test(nextTicker)) {
      const failure = normalizeFailure({ raw: "Ticker is required." })
      setState((prev) => ({ ...prev, status: failureState(failure), failure }))
      return
    }

    closeSource(eventSourceRef.current)
    startTransition(() => router.replace(queryHref(nextTicker, nextYears, false)))
    setState({ ...initialState, ticker: nextTicker, years: nextYears, status: "checking_backend" })

    try {
      await checkBackendReadiness()
      setState((prev) => ({ ...prev, status: "queued", failure: null }))
      const response = await fetch(`${apiBase()}/jobs`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ ticker: nextTicker, years: nextYears }),
      })
      const dispatch = await response.json().catch(() => null)
      if (!response.ok || !isObject(dispatch) || typeof dispatch.job_id !== "string") {
        const failure = normalizeFailure({ payload: dispatch, status: response.status, raw: isObject(dispatch) && typeof dispatch.detail === "string" ? dispatch.detail : null })
        setState((prev) => ({ ...prev, status: failureState(failure), failure }))
        toast.error("Model build failed.", { description: failure.userMessage })
        return
      }

      const jobId = dispatch.job_id
      setState((prev) => ({ ...prev, jobId, status: "queued", failure: null }))
      const streamPath = typeof dispatch.stream_url === "string" ? dispatch.stream_url : `/jobs/${jobId}/stream`
      const source = new EventSource(`${apiBase()}${streamPath}`)
      let completionRequested = false
      eventSourceRef.current = source

      const handler = (rawEvent: MessageEvent) => {
        let parsed: unknown
        try { parsed = JSON.parse(rawEvent.data) } catch { return }
        if (!isJobEvent(parsed)) return

        setState((prev) => {
          const events = prev.events.some((event) => event.id === parsed.id) ? prev.events : [...prev.events, parsed]
          const next: State = { ...prev, events }
          if (parsed.event.endsWith(".started")) next.status = "running"
          if (parsed.event === "orchestrator.failed" || parsed.event === "orchestrator.crashed") {
            const failure = normalizeFailure({ payload: parsed.payload, raw: isObject(parsed.payload) && typeof parsed.payload.error === "string" ? parsed.payload.error : null, source: "orchestrator" })
            next.status = failureState(failure)
            next.failure = failure
          }
          return next
        })

        if (parsed.event === "orchestrator.completed" && !completionRequested) {
          completionRequested = true
          void finalizeBuild(jobId, source)
        }

        if (parsed.event === "orchestrator.failed" || parsed.event === "orchestrator.crashed") {
          closeSource(source)
        }
      }

      ;["queued", "orchestrator.started", "orchestrator.reasoning_completed", "data_worker.started", "data_worker.completed", "data_worker.failed", "data_agent.crashed", "data_agent.reasoning_completed", "modeling_worker.started", "modeling_worker.completed", "modeling_worker.failed", "modeling_agent.crashed", "modeling_agent.reasoning_completed", "qc.completed", "qc_worker.failed", "qc_agent.crashed", "qc_agent.reasoning_completed", "orchestrator.completed", "orchestrator.failed", "orchestrator.crashed"].forEach((evt) => source.addEventListener(evt, handler as EventListener))
      source.onmessage = handler
    } catch (error) {
      const failure = toPublicFailure(error)
      setState((prev) => ({ ...prev, status: failureState(failure), failure }))
      toast.error("Model build failed.", { description: failure.userMessage })
    }
  }, [checkBackendReadiness, closeSource, finalizeBuild, normalizedTicker, router, state.years, toPublicFailure])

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
        throw normalizeFailure({ payload, status: response.status, raw: isObject(payload) && typeof payload.detail === "string" ? payload.detail : null })
      }
      await loadModelData(state.jobId, payload.version_label, { silentToast: true })
    } catch (error) {
      const failure = toPublicFailure(error)
      toast.error("Assumptions could not be applied.", { description: failure.userMessage })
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

  const headerDescription = state.summary?.company
    ? `Forecast horizon ${state.years} years${state.summary.latest_year ? ` | latest FY ${state.summary.latest_year}` : ""}`
    : state.status === "checking_backend"
      ? "Verifying the model service before the build starts."
      : state.status === "queued" || state.status === "running"
        ? "The build is in progress. Public output will appear only when real data is ready."
        : state.status === "service_unavailable"
          ? "The public build could not reach the backend service."
          : state.status === "failed"
            ? "The build stopped before the first public result was ready."
            : "Build the model, review core outputs, adjust assumptions, and export the workbook."

  const sidebarPrimaryLabel = showLoading
    ? "Building model..."
    : showFailure
      ? "Retry build"
      : state.status === "ready"
        ? "Rebuild model"
        : "Open workbench"

  const traceAction = hasDiagnostics ? (
    <Sheet open={traceOpen} onOpenChange={setTraceOpen}>
      <SheetTrigger asChild>
        <Button variant="outline" size="sm">View diagnostics</Button>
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
  ) : null

  return (
    <PageShell>
      <p className="sr-only" role="status" aria-live="polite">{statusMessage}</p>
      <SectionCard
        title={executiveTitle}
        description={headerDescription}
        actions={
          <>
            {state.status === "ready" && state.jobId ? <Button variant="outline" onClick={downloadWorkbook} disabled={downloading}>{downloading ? <Spinner /> : <DownloadIcon data-icon="inline-start" />}Download workbook</Button> : null}
            {traceAction}
          </>
        }
      >
        {showReadyContent ? (
          <>
            <div className="flex flex-wrap gap-2">
              <Badge variant={statusBadgeVariant(state.summary?.status ?? state.status)}>{state.summary?.status ?? statusLabel(state.status)}</Badge>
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
            {state.versions.length > 0 ? (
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
          </>
        ) : (
          <div className="flex flex-col gap-4">
            <div className="flex flex-wrap gap-2">
              <Badge variant={showFailure ? "destructive" : "outline"}>{statusLabel(state.status)}</Badge>
              {(normalizedTicker || queryTicker) ? <Badge variant="outline">{normalizedTicker || queryTicker}</Badge> : null}
              <Badge variant="outline">{state.years} years</Badge>
            </div>
            <p className="text-sm text-muted-foreground">
              {showFailure
                ? "Inputs are preserved below. Retry the build or edit the inputs before trying again."
                : state.status === "idle"
                  ? "Start with a ticker and forecast horizon to generate the first public model output."
                  : "The workbench is waiting for verified backend output before showing model results."}
            </p>
          </div>
        )}
      </SectionCard>

      <section className="grid gap-6 xl:grid-cols-[19rem_minmax(0,1fr)]">
        <aside className="flex flex-col gap-6">
          <SectionCard id="build-parameters" title="Build parameters" description="Keep the first action simple: ticker, horizon, then open the model." contentClassName="gap-5">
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
                  {yearsError ? <FieldDescription>{yearsError}</FieldDescription> : <FieldDescription>Choose between one and ten forecast years.</FieldDescription>}
                </Field>
              </FieldGroup>
              <div className="flex flex-col gap-2">
                <Button type="submit" disabled={!formValid || showLoading}>
                  {showLoading ? <Spinner /> : state.status === "ready" || showFailure ? <RefreshCcwIcon data-icon="inline-start" /> : <PlayIcon data-icon="inline-start" />}
                  {sidebarPrimaryLabel}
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
          {state.status === "ready" && state.assumptions ? <AssumptionPanel assumptions={state.assumptions} onChange={(next) => setState((prev) => ({ ...prev, assumptions: next }))} onApply={applyAssumptions} onReset={() => setState((prev) => ({ ...prev, assumptions: prev.defaultAssumptions ?? initialAssumptions }))} applying={state.applying} /> : null}
        </aside>

        <section className="flex min-w-0 flex-col gap-6">
          {showFailure && state.failure ? (
            <FailurePanel
              failure={state.failure}
              ticker={normalizedTicker || queryTicker}
              years={state.years}
              hasDiagnostics={hasDiagnostics}
              onRetry={() => { void startBuild() }}
              onEditInputs={focusBuildParameters}
              onShowDiagnostics={() => setTraceOpen(true)}
            />
          ) : null}
          {showEmptyState ? <WorkspaceEmptyState /> : null}
          {showLoading ? <WorkspaceLoadingState ticker={normalizedTicker || queryTicker} status={loadingStatus} /> : null}
          {state.status === "ready" ? <SummaryPanel summary={state.summary} /> : null}
          {state.status === "ready" && state.body ? <ModelViewer initial={{ ok: true, body: state.body, paramsJobId: state.jobId }} /> : null}
        </section>
      </section>
    </PageShell>
  )
}




