'use client'

import { useState } from 'react'

type Section = 'income' | 'balance' | 'cashflow' | 'assumptions' | 'checks'

type StatementMap = Record<string, Record<string, number | null>>

type Checks = {
  balance_sheet: Record<string, number | null>
  cash_reconciliation: Record<string, number | null>
  balance_sheet_check_pass: boolean
  cash_reconciliation_pass: boolean
}

type ChecksLike = {
  balance_sheet?: unknown
  cash_reconciliation?: unknown
  balance_sheet_check_pass?: unknown
  cash_reconciliation_pass?: unknown
} | null

type ModelShape = {
  ticker: string | null
  company?: string | null
  cik?: string | null
  fiscal_years: string[]
  income_statement?: StatementMap
  balance_sheet?: StatementMap
  cash_flow?: StatementMap
  assumptions?: StatementMap
  checks?: ChecksLike
}

const fmt = (value: number | null) => {
  if (value === null || Number.isNaN(value)) return '—'
  const abs = Math.abs(value)
  if (abs >= 1e9) return `${(value / 1e9).toFixed(2)}B`
  if (abs >= 1e6) return `${(value / 1e6).toFixed(2)}M`
  if (abs >= 1e3) return `${(value / 1e3).toFixed(2)}K`
  return value.toFixed(2)
}

const fmtPct = (value: number | null) => (value === null ? '—' : `${(value * 100).toFixed(1)}%`)

const isPercent = (key: string) => ['margin', 'rate', 'pct'].some((token) => key.includes(token))

const sections: { key: Section; label: string }[] = [
  { key: 'income', label: 'Income Statement' },
  { key: 'balance', label: 'Balance Sheet' },
  { key: 'cashflow', label: 'Cash Flow' },
  { key: 'assumptions', label: 'Assumptions' },
  { key: 'checks', label: 'QC Checks' },
]

const panelConfig: Record<Section, { keys: string[]; render: (value: number | null, key?: string) => string }> = {
  income: {
    keys: ['revenue','cogs','gross_profit','opex','rd','sga','operating_income','interest_expense','ebt','tax','net_income'],
    render: (value, key) => (isPercent(key ?? '') && value !== null ? fmtPct(value) : fmt(value)),
  },
  balance: {
    keys: ['cash','receivables','inventory','current_assets','ppe_net','total_assets','payables','current_liab','long_term_debt','total_liab','equity'],
    render: fmt,
  },
  cashflow: {
    keys: ['beginning_cash','ocf','capex','free_cash_flow','icf','fcf_financing','fx_effect','change_in_cash','ending_cash','cash_reconciliation'],
    render: fmt,
  },
  assumptions: {
    keys: ['revenue_growth','gross_margin','opex_pct','rd_pct','sga_pct','operating_margin','net_margin','tax_rate','ocf_margin','capex_pct','fcf_margin'],
    render: (value, key) => (isPercent(key ?? '') && value !== null ? fmtPct(value) : fmt(value)),
  },
  checks: {
    keys: ['balance_sheet','cash_reconciliation'],
    render: fmt,
  },
}

const toNumberOrNull = (value: unknown): number | null => (typeof value === 'number' ? value : null)

const toStatementMap = (value: unknown): StatementMap => {
  if (typeof value !== 'object' || value === null) return {}
  const record = value as Record<string, unknown>
  return Object.fromEntries(
    Object.entries(record).map(([year, table]) => [
      year,
      typeof table === 'object' && table !== null
        ? Object.fromEntries(Object.entries(table as Record<string, unknown>).map(([key, value]) => [key, toNumberOrNull(value)]))
        : {},
    ]),
  )
}

const toChecks = (raw: ChecksLike): Checks => {
  const toRecord = (value: unknown): Record<string, number | null> => {
    if (typeof value !== 'object' || value === null) return {}
    const record = value as Record<string, unknown>
    return Object.fromEntries(
      Object.entries(record).map(([year, entry]) => [year, typeof entry === 'number' ? entry : null]),
    )
  }

  const balanceSheet = toRecord(raw?.balance_sheet)
  const cashReconciliation = toRecord(raw?.cash_reconciliation)

  return {
    balance_sheet: balanceSheet,
    cash_reconciliation: cashReconciliation,
    balance_sheet_check_pass: typeof raw?.balance_sheet_check_pass === 'boolean' ? raw.balance_sheet_check_pass : false,
    cash_reconciliation_pass: typeof raw?.cash_reconciliation_pass === 'boolean' ? raw.cash_reconciliation_pass : false,
  }
}

const normalizeShape = (payload: unknown, fallbackTicker: string): ModelShape => {
  if (typeof payload !== 'object' || payload === null) {
    return { ticker: fallbackTicker, fiscal_years: [] }
  }

  const record = payload as Record<string, unknown>
  const fiscalYears = Array.isArray(record.fiscal_years)
    ? record.fiscal_years.filter((entry): entry is string => typeof entry === 'string')
    : []

  return {
    ticker: typeof record.ticker === 'string' ? record.ticker : fallbackTicker,
    company: typeof record.company === 'string' ? record.company : null,
    cik: typeof record.cik === 'string' ? record.cik : null,
    fiscal_years: fiscalYears,
    income_statement: toStatementMap(record.income_statement),
    balance_sheet: toStatementMap(record.balance_sheet),
    cash_flow: toStatementMap(record.cash_flow),
    assumptions: toStatementMap(record.assumptions),
    checks: typeof record.checks === 'object' && record.checks !== null ? (record.checks as ChecksLike) : null,
  }
}

function PanelContent({ section, data }: { section: Section; data: ModelShape }) {
  if (section === 'checks') {
    const checks = toChecks(data.checks ?? null)
    const rows: [string, { pass: boolean; detail: string }][] = [
      ['Automated QC checks', { pass: checks.balance_sheet_check_pass && checks.cash_reconciliation_pass, detail: `balance_sheet_check_pass=${checks.balance_sheet_check_pass.toString()}; cash_reconciliation_pass=${checks.cash_reconciliation_pass.toString()}` }],
      ['Balance sheet identity', { pass: checks.balance_sheet_check_pass, detail: 'max |assets - liabilities - equity| < 1' }],
      ['Cash identity', { pass: checks.cash_reconciliation_pass, detail: 'max |ending cash - beginning cash - change in cash| < 1' }],
    ]

    const numericChecks: { title: string; source: Record<string, number | null>; threshold: number }[] = [
      { title: 'Balance sheet identity error', source: checks.balance_sheet, threshold: 1 },
      { title: 'Cash reconciliation error', source: checks.cash_reconciliation, threshold: 1 },
    ]

    return (
      <section className="space-y-5">
        <div className="rounded-xl border border-zinc-200 bg-white p-4 shadow-sm">
          <div className="text-sm font-semibold text-zinc-800">Automated QC flags</div>
          <ul className="mt-3 flex flex-wrap gap-3 text-sm">
            {rows.map(([label, value]) => (
              <li key={label} className="flex items-start gap-2">
                <span className={`mt-0.5 inline-flex h-2 w-2 rounded-full ${value.pass ? 'bg-emerald-500' : 'bg-amber-500'}`} />
                <div>
                  <div className="font-medium text-zinc-800">{label}</div>
                  <div className="text-xs text-zinc-600">{value.detail}</div>
                </div>
              </li>
            ))}
          </ul>
        </div>

        <div className="grid gap-4 lg:grid-cols-2">
          {numericChecks.map(({ title, source, threshold }) => (
            <div key={title} className="rounded-xl border border-zinc-200 bg-white p-4 shadow-sm">
              <div className="text-sm font-semibold text-zinc-800">{title}</div>
              <div className="mt-3 flex flex-wrap gap-2">
                {data.fiscal_years.map((year) => {
                  const value = source[year]
                  const pass = value === null || Math.abs(value) < threshold
                  return (
                    <span key={year} className={`inline-flex min-w-[5rem] justify-end rounded-md px-2 py-1 text-xs ${pass ? 'bg-emerald-50 text-emerald-700' : 'bg-amber-50 text-amber-700'}`}>
                      {year}: {fmt(value)}
                    </span>
                  )
                })}
              </div>
            </div>
          ))}
        </div>
      </section>
    )
  }

  const ruleKeys = panelConfig[section].keys
  const sourceMap: Record<Section, StatementMap | undefined> = {
    income: data.income_statement,
    balance: data.balance_sheet,
    cashflow: data.cash_flow,
    assumptions: data.assumptions,
    checks: {},
  }
  const numbers = sourceMap[section]

  return (
    <div className="overflow-auto rounded-2xl border border-zinc-200 bg-white text-sm shadow-sm">
      <table className="min-w-[640px]">
        <thead>
          <tr className="bg-zinc-50 text-left text-zinc-600">
            <th className="sticky left-0 z-10 bg-zinc-50 px-3 py-2 font-medium">Item</th>
            {data.fiscal_years.map((year) => (
              <th key={year} className="px-3 py-2 font-medium">{year}</th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-zinc-100">
          {ruleKeys.map((key) => (
            <tr key={key} className="hover:bg-zinc-50/60">
              <td className="sticky left-0 z-10 bg-white px-3 py-2 font-medium text-zinc-900">{key.replace(/_/g, ' ')}</td>
              {data.fiscal_years.map((year) => {
                const value = numbers?.[year]?.[key] ?? null
                return (
                  <td key={year} className="px-3 py-2 tabular-nums text-zinc-900">
                    {panelConfig[section].render(value, key)}
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export default function ModelViewer({ initial }: { initial: { ok: boolean; body: unknown; paramsJobId?: string } }) {
  const [active, setActive] = useState<Section>('income')
  const shapedData = normalizeShape(initial.body, 'AAPL')

  return (
    <main className="mx-auto min-h-[100dvh] max-w-6xl px-4 py-8">
      <header className="mb-6">
        <h1 className="text-3xl font-bold tracking-tight">Three-Statement Model</h1>
        <p className="mt-2 text-zinc-600">
          {shapedData.ticker ? `${shapedData.ticker} · ${shapedData.company || 'Unknown company'} · Years: ${shapedData.fiscal_years.join(', ')}` : 'Job result'}
        </p>
      </header>

      <nav className="flex flex-wrap gap-2 rounded-xl border border-zinc-200 bg-white p-2">
        {sections.map(({ key: sectionKey, label }) => (
          <button
            key={sectionKey}
            onClick={() => setActive(sectionKey)}
            className={`rounded-lg px-3 py-1.5 text-sm font-medium transition ${active === sectionKey ? 'bg-zinc-900 text-white shadow' : 'text-zinc-700 hover:bg-zinc-50'}`}
          >
            {label}
          </button>
        ))}
      </nav>

      <section className="mt-5">
        <PanelContent section={active} data={shapedData} />
      </section>
    </main>
  )
}
