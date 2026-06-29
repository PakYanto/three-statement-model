"use client"

import type { ReactNode } from "react"

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from "@/components/ui/empty"
import { ScrollArea, ScrollBar } from "@/components/ui/scroll-area"
import { Table, TableBody, TableCaption, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { FinancialTable } from "@/components/product/financial-table"
import { MetricCard, SectionCard } from "@/components/product/workbench-primitives"

type Section = "overview" | "income" | "balance" | "cashflow" | "assumptions" | "metrics" | "checks"
type StatementMap = Record<string, Record<string, number | null>>

type QualityCheck = {
  id?: string
  label?: string
  status?: string
  severity?: string
  materiality?: string
  detail?: string
  remediation?: string
}

type Checks = {
  balance_sheet: Record<string, number | null>
  cash_reconciliation: Record<string, number | null>
  balance_sheet_check_pass: boolean
  cash_reconciliation_pass: boolean
  quality_checks: QualityCheck[]
  calculation_integrity?: string
  decision_readiness?: string
  model_status?: string
  critical_issue_count?: number
  largest_unreconciled_difference?: Record<string, unknown>
  reconciliation_bridge?: Record<string, unknown>
  source_gaps?: Record<string, unknown>[]
}

type ChecksLike = Record<string, unknown> | null

type ModelShape = {
  ticker: string | null
  company?: string | null
  cik?: string | null
  fiscal_years: string[]
  income_statement?: StatementMap
  balance_sheet?: StatementMap
  cash_flow?: StatementMap
  assumptions?: StatementMap
  investor_metrics?: StatementMap
  checks?: ChecksLike
  source_basis?: Record<string, unknown>
  quality?: Record<string, unknown>
  warnings?: string[]
  source_gaps?: Record<string, unknown>[]
  reconciliation_bridge?: Record<string, unknown>
}

const sections: { key: Section; label: string }[] = [
  { key: "overview", label: "Readiness" },
  { key: "income", label: "Income Statement" },
  { key: "balance", label: "Balance Sheet" },
  { key: "cashflow", label: "Cash Flow" },
  { key: "assumptions", label: "Assumptions" },
  { key: "metrics", label: "Screen Metrics" },
  { key: "checks", label: "Model Checks" },
]

const panelConfig: Record<Exclude<Section, "overview" | "checks">, { keys: string[]; render: (value: number | null, key?: string) => string }> = {
  income: {
    keys: ["revenue", "cogs", "gross_profit", "opex", "rd", "sga", "operating_income", "interest_expense", "ebt", "tax", "net_income"],
    render: (value, key) => (isPercent(key ?? "") && value !== null ? fmtPct(value) : fmt(value)),
  },
  balance: {
    keys: ["cash", "receivables", "inventory", "current_assets", "ppe_net", "total_assets", "payables", "current_liab", "long_term_debt", "total_liab", "equity", "check"],
    render: fmt,
  },
  cashflow: {
    keys: ["beginning_cash", "ocf", "capex", "free_cash_flow", "icf", "fcf_financing", "fx_effect", "change_in_cash", "ending_cash", "cash_reconciliation"],
    render: fmt,
  },
  assumptions: {
    keys: ["revenue_growth", "gross_margin", "opex_pct", "rd_pct", "sga_pct", "operating_margin", "net_margin", "tax_rate", "ocf_margin", "capex_pct", "fcf_margin"],
    render: (value, key) => (isPercent(key ?? "") && value !== null ? fmtPct(value) : fmt(value)),
  },
  metrics: {
    keys: ["revenue_growth", "gross_margin", "operating_margin", "net_margin", "ocf_margin", "fcf_margin", "cash_conversion", "net_cash", "roic"],
    render: (value, key) => (isPercent(key ?? "") && value !== null ? fmtPct(value) : fmt(value)),
  },
}

function fmt(value: number | null) {
  if (value === null || Number.isNaN(value)) return "-"
  const abs = Math.abs(value)
  if (abs >= 1e9) return `${(value / 1e9).toFixed(2)}B`
  if (abs >= 1e6) return `${(value / 1e6).toFixed(2)}M`
  if (abs >= 1e3) return `${(value / 1e3).toFixed(2)}K`
  return value.toFixed(2)
}

function fmtPct(value: number | null) {
  return value === null ? "-" : `${(value * 100).toFixed(1)}%`
}

function isPercent(key: string) {
  return ["margin", "rate", "pct", "growth", "conversion"].some((token) => key.includes(token))
}

const statusTone = (value: string) => {
  const normalized = value.toLowerCase()
  if (normalized.includes("pass") || normalized === "completed" || normalized.includes("ready")) return "secondary" as const
  if (normalized.includes("fail") || normalized.includes("critical") || normalized.includes("not ready")) return "destructive" as const
  return "outline" as const
}

const toNumberOrNull = (value: unknown): number | null => (typeof value === "number" ? value : null)

const toStatementMap = (value: unknown): StatementMap => {
  if (typeof value !== "object" || value === null) return {}
  const record = value as Record<string, unknown>
  return Object.fromEntries(
    Object.entries(record).map(([year, table]) => [
      year,
      typeof table === "object" && table !== null
        ? Object.fromEntries(Object.entries(table as Record<string, unknown>).map(([key, entry]) => [key, toNumberOrNull(entry)]))
        : {},
    ]),
  )
}

const toChecks = (raw: ChecksLike): Checks => {
  const toRecord = (value: unknown): Record<string, number | null> => {
    if (typeof value !== "object" || value === null) return {}
    const record = value as Record<string, unknown>
    return Object.fromEntries(Object.entries(record).map(([year, entry]) => [year, typeof entry === "number" ? entry : null]))
  }
  const qualityChecks = Array.isArray(raw?.quality_checks)
    ? raw.quality_checks.filter((entry): entry is QualityCheck => typeof entry === "object" && entry !== null)
    : []
  return {
    balance_sheet: toRecord(raw?.balance_sheet),
    cash_reconciliation: toRecord(raw?.cash_reconciliation),
    balance_sheet_check_pass: typeof raw?.balance_sheet_check_pass === "boolean" ? raw.balance_sheet_check_pass : false,
    cash_reconciliation_pass: typeof raw?.cash_reconciliation_pass === "boolean" ? raw.cash_reconciliation_pass : false,
    quality_checks: qualityChecks,
    calculation_integrity: typeof raw?.calculation_integrity === "string" ? raw.calculation_integrity : undefined,
    decision_readiness: typeof raw?.decision_readiness === "string" ? raw.decision_readiness : undefined,
    model_status: typeof raw?.model_status === "string" ? raw.model_status : undefined,
    critical_issue_count: typeof raw?.critical_issue_count === "number" ? raw.critical_issue_count : undefined,
    largest_unreconciled_difference:
      typeof raw?.largest_unreconciled_difference === "object" && raw.largest_unreconciled_difference !== null
        ? (raw.largest_unreconciled_difference as Record<string, unknown>)
        : undefined,
    reconciliation_bridge:
      typeof raw?.reconciliation_bridge === "object" && raw.reconciliation_bridge !== null
        ? (raw.reconciliation_bridge as Record<string, unknown>)
        : undefined,
    source_gaps: Array.isArray(raw?.source_gaps)
      ? raw.source_gaps.filter((entry): entry is Record<string, unknown> => typeof entry === "object" && entry !== null)
      : [],
  }
}

const normalizeShape = (payload: unknown, fallbackTicker: string): ModelShape => {
  if (typeof payload !== "object" || payload === null) return { ticker: fallbackTicker, fiscal_years: [] }
  const record = payload as Record<string, unknown>
  const fiscalYears = Array.isArray(record.fiscal_years)
    ? record.fiscal_years.filter((entry): entry is string => typeof entry === "string")
    : []
  const warnings = Array.isArray(record.warnings) ? record.warnings.filter((entry): entry is string => typeof entry === "string") : []
  return {
    ticker: typeof record.ticker === "string" ? record.ticker : fallbackTicker,
    company: typeof record.company === "string" ? record.company : null,
    cik: typeof record.cik === "string" ? record.cik : null,
    fiscal_years: fiscalYears,
    income_statement: toStatementMap(record.income_statement),
    balance_sheet: toStatementMap(record.balance_sheet),
    cash_flow: toStatementMap(record.cash_flow),
    assumptions: toStatementMap(record.assumptions),
    investor_metrics: toStatementMap(record.investor_metrics),
    checks: typeof record.checks === "object" && record.checks !== null ? (record.checks as ChecksLike) : null,
    source_basis: typeof record.source_basis === "object" && record.source_basis !== null ? (record.source_basis as Record<string, unknown>) : {},
    quality: typeof record.quality === "object" && record.quality !== null ? (record.quality as Record<string, unknown>) : {},
    warnings,
    source_gaps: Array.isArray(record.source_gaps)
      ? record.source_gaps.filter((entry): entry is Record<string, unknown> => typeof entry === "object" && entry !== null)
      : [],
    reconciliation_bridge:
      typeof record.reconciliation_bridge === "object" && record.reconciliation_bridge !== null
        ? (record.reconciliation_bridge as Record<string, unknown>)
        : {},
  }
}

function downloadJson(filename: string, payload: unknown) {
  const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" })
  const url = URL.createObjectURL(blob)
  const link = document.createElement("a")
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
}

function DetailDatum({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="flex flex-col gap-2 rounded-xl border border-border/55 bg-muted/15 p-4 sm:p-5">
      <div className="text-[0.72rem] font-semibold uppercase tracking-[0.16em] text-muted-foreground/90">{label}</div>
      <div className="text-sm font-medium leading-7 text-foreground [overflow-wrap:anywhere]">{value}</div>
    </div>
  )
}

function Overview({ data }: { data: ModelShape }) {
  const quality = data.quality ?? {}
  const source = data.source_basis ?? {}
  const calc = String(quality.calculation_integrity ?? "unknown")
  const readiness = String(quality.decision_readiness ?? "screen-grade")

  return (
    <div className="flex flex-col gap-5 lg:gap-6">
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4 lg:gap-5">
        <MetricCard label="Calculation integrity" value={calc} aside={<Badge variant={statusTone(calc)}>{calc}</Badge>} />
        <MetricCard label="Decision readiness" value={readiness} aside={<Badge variant={statusTone(readiness)}>{readiness}</Badge>} />
        <MetricCard label="Model basis" value={String(source.status ?? "historical_screen_only")} />
        <MetricCard label="Market data" value={String(source.market_data_status ?? "not_connected")} />
      </div>
      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_23rem]">
        <SectionCard title="Source basis" description="Model scope and evidence footing for the loaded statements." contentClassName="gap-0">
          <div className="grid gap-4 md:grid-cols-2 lg:gap-5">
            <DetailDatum label="Source" value={String(source.source ?? "SEC EDGAR companyfacts (XBRL us-gaap)")} />
            <DetailDatum label="Units" value={String(source.units ?? "USD actual dollars")} />
            <DetailDatum label="Generated" value={String(source.generated_at ?? "n/a")} />
            <DetailDatum label="Fiscal years" value={data.fiscal_years.join(", ") || "-"} />
          </div>
        </SectionCard>
        <SectionCard title="Coverage notes" description="What this output can and cannot support yet.">
          {data.warnings && data.warnings.length > 0 ? (
            <Alert className="border-border/60 bg-muted/20">
              <AlertTitle>Evidence gaps</AlertTitle>
              <AlertDescription>
                <ul className="mt-3 flex list-disc flex-col gap-2 pl-5 text-sm leading-7">
                  {data.warnings.map((warning) => <li key={warning}>{warning}</li>)}
                </ul>
              </AlertDescription>
            </Alert>
          ) : (
            <Empty className="border px-4 py-8">
              <EmptyHeader>
                <EmptyTitle>No explicit warnings returned</EmptyTitle>
                <EmptyDescription>This version did not include additional coverage notes.</EmptyDescription>
              </EmptyHeader>
            </Empty>
          )}
        </SectionCard>
      </div>
    </div>
  )
}

function ChecksPanel({ data }: { data: ModelShape }) {
  const checks = toChecks(data.checks ?? null)
  const quality = data.quality ?? {}
  const calculationIntegrity = checks.calculation_integrity ?? String(quality.calculation_integrity ?? "unknown")
  const decisionReadiness = checks.decision_readiness ?? String(quality.decision_readiness ?? "screen-grade")
  const criticalIssueCount = checks.critical_issue_count ?? (typeof quality.critical_issue_count === "number" ? quality.critical_issue_count : 0)
  const largest = checks.largest_unreconciled_difference ?? (typeof quality.largest_unreconciled_difference === "object" && quality.largest_unreconciled_difference !== null ? quality.largest_unreconciled_difference as Record<string, unknown> : {})
  const sourceGaps = checks.source_gaps?.length ? checks.source_gaps : data.source_gaps ?? []
  const bridge = checks.reconciliation_bridge ?? data.reconciliation_bridge ?? {}
  const largestText = typeof largest.absolute_value === "number"
    ? `${String(largest.check ?? "check")} | ${String(largest.year ?? "year")} | ${fmt(typeof largest.value === "number" ? largest.value : largest.absolute_value as number)}`
    : "No unreconciled difference recorded"
  const hasCriticalIssues = criticalIssueCount > 0 || calculationIntegrity.toLowerCase().includes("fail")
  const rows: [string, boolean, string][] = [
    ["Balance sheet identity", checks.balance_sheet_check_pass, "Assets tie to liabilities plus equity within tolerance."],
    ["Cash reconciliation", checks.cash_reconciliation_pass, "Ending cash ties to beginning cash plus cash-flow movement."],
  ]

  return (
    <div className="flex flex-col gap-5 lg:gap-6">
      <Alert variant={hasCriticalIssues ? "destructive" : "default"}>
        <AlertTitle>{hasCriticalIssues ? "Model generated, but not decision-ready yet." : "Model checks passed for screen-grade use."}</AlertTitle>
        <AlertDescription>
          {hasCriticalIssues
            ? "Use this output as a diagnostic model until reconciliation breaks and source gaps are reviewed."
            : "Calculation checks pass, while decision readiness still depends on source coverage and forecast assumptions."}
        </AlertDescription>
      </Alert>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4 lg:gap-5">
        <MetricCard label="Calculation integrity" value={calculationIntegrity} aside={<Badge variant={statusTone(calculationIntegrity)}>{calculationIntegrity}</Badge>} />
        <MetricCard label="Decision readiness" value={decisionReadiness} aside={<Badge variant={statusTone(decisionReadiness)}>{decisionReadiness}</Badge>} />
        <MetricCard label="Critical issues" value={String(criticalIssueCount)} />
        <MetricCard label="Largest unreconciled difference" value={largestText} />
      </div>
      <SectionCard title="Core mechanical checks" description="Unavailable checks remain evidence gaps. They are not treated as passes.">
        <div className="grid gap-4 md:grid-cols-2 lg:gap-5">
          {rows.map(([label, pass, detail]) => (
            <div key={label} className="rounded-xl border border-border/60 bg-muted/20 p-4 sm:p-5">
              <Badge variant={pass ? "secondary" : "destructive"}>{pass ? "PASS" : "FAIL"}</Badge>
              <div className="mt-3 font-medium text-foreground">{label}</div>
              <div className="mt-2 text-sm leading-7 text-muted-foreground">{detail}</div>
            </div>
          ))}
        </div>
      </SectionCard>
      <SectionCard
        title="Issue log"
        description="QC findings, source gaps, and reconciliation artifacts."
        actions={
          <>
            <Button type="button" variant="outline" size="sm" onClick={() => downloadJson("issue-log.json", checks.quality_checks)}>Download issue log</Button>
            <Button type="button" variant="outline" size="sm" onClick={() => downloadJson("source-gaps.json", sourceGaps)}>Download source gaps</Button>
            <Button type="button" variant="outline" size="sm" onClick={() => downloadJson("reconciliation-bridge.json", bridge)}>Download bridge</Button>
          </>
        }
        contentClassName="gap-0"
      >
        {checks.quality_checks.length > 0 ? (
          <ScrollArea className="w-full whitespace-nowrap rounded-xl border border-border/60">
            <Table>
              <TableCaption className="sr-only">QC issue log for the loaded model version.</TableCaption>
              <TableHeader>
                <TableRow>
                  <TableHead className="px-3">Check</TableHead>
                  <TableHead className="px-3">Status</TableHead>
                  <TableHead className="px-3">Severity</TableHead>
                  <TableHead className="px-3">Detail</TableHead>
                  <TableHead className="px-3">Remediation</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {checks.quality_checks.map((item) => (
                  <TableRow key={item.id ?? item.label}>
                    <TableCell className="px-3 font-medium text-foreground">{item.label ?? item.id}</TableCell>
                    <TableCell className="px-3"><Badge variant={item.status === "pass" ? "secondary" : item.status === "fail" ? "destructive" : "outline"}>{item.status ?? "unknown"}</Badge></TableCell>
                    <TableCell className="px-3 text-muted-foreground">{item.severity ?? "-"}</TableCell>
                    <TableCell className="px-3 text-muted-foreground">{item.detail ?? "-"}</TableCell>
                    <TableCell className="px-3 text-muted-foreground">{item.remediation ?? "-"}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
            <ScrollBar orientation="horizontal" />
          </ScrollArea>
        ) : (
          <Empty className="border px-4 py-8">
            <EmptyHeader>
              <EmptyTitle>No structured issue log returned</EmptyTitle>
              <EmptyDescription>This version did not return a populated QC issue table.</EmptyDescription>
            </EmptyHeader>
          </Empty>
        )}
      </SectionCard>
    </div>
  )
}

function TablePanel({ section, data }: { section: Exclude<Section, "overview" | "checks">; data: ModelShape }) {
  const sourceMap: Record<Exclude<Section, "overview" | "checks">, StatementMap | undefined> = {
    income: data.income_statement,
    balance: data.balance_sheet,
    cashflow: data.cash_flow,
    assumptions: data.assumptions,
    metrics: data.investor_metrics,
  }
  const numbers = sourceMap[section]
  const config = panelConfig[section]
  const source = data.source_basis ?? {}
  const title = sections.find((entry) => entry.key === section)?.label ?? section

  return (
    <FinancialTable
      title={title}
      description={`${data.company || data.ticker} | ${String(source.units ?? "USD actual dollars")} | ${String(source.source ?? "SEC EDGAR companyfacts")}`}
      caption={`${title} table for ${data.company || data.ticker}`}
      fiscalYears={data.fiscal_years}
      rowKeys={config.keys}
      numbers={numbers}
      render={config.render}
    />
  )
}

function PanelContent({ section, data }: { section: Section; data: ModelShape }) {
  if (section === "overview") return <Overview data={data} />
  if (section === "checks") return <ChecksPanel data={data} />
  return <TablePanel section={section} data={data} />
}

export default function ModelViewer({ initial }: { initial: { ok: boolean; body: unknown; paramsJobId?: string } }) {
  const shapedData = normalizeShape(initial.body, "AAPL")
  const quality = shapedData.quality ?? {}
  const calc = String(quality.calculation_integrity ?? "unknown")
  const readiness = String(quality.decision_readiness ?? "screen-grade")

  return (
    <SectionCard
      title="Statements"
      description={shapedData.ticker ? `${shapedData.ticker} | ${shapedData.company || "Unknown company"} | CIK ${shapedData.cik || "n/a"}` : "Job result"}
      actions={
        <>
          <Badge variant={statusTone(calc)}>{calc}</Badge>
          <Badge variant={statusTone(readiness)}>{readiness}</Badge>
        </>
      }
      contentClassName="gap-6"
    >
      <Tabs defaultValue="overview" className="gap-6">
        <TabsList variant="line" className="h-auto w-full flex-wrap justify-start gap-1.5 border-b bg-transparent p-0 pb-2">
          {sections.map(({ key, label }) => (
            <TabsTrigger key={key} value={key} className="h-10 flex-none px-4">
              {label}
            </TabsTrigger>
          ))}
        </TabsList>
        {sections.map(({ key }) => (
          <TabsContent key={key} value={key} className="mt-0 pt-1">
            <PanelContent section={key} data={shapedData} />
          </TabsContent>
        ))}
      </Tabs>
    </SectionCard>
  )
}
