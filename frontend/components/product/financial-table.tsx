import { ScrollArea, ScrollBar } from "@/components/ui/scroll-area"
import { Table, TableBody, TableCaption, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { SectionCard } from "@/components/product/workbench-primitives"

type StatementMap = Record<string, Record<string, number | null>>

type FinancialTableProps = {
  title: string
  description: string
  caption: string
  fiscalYears: string[]
  rowKeys: string[]
  numbers?: StatementMap
  render: (value: number | null, key?: string) => string
}

export function FinancialTable({ title, description, caption, fiscalYears, rowKeys, numbers, render }: FinancialTableProps) {
  return (
    <SectionCard title={title} description={description} contentClassName="gap-1">
      <ScrollArea className="w-full whitespace-nowrap rounded-xl border border-border/60 bg-card/70">
        <Table>
          <TableCaption className="sr-only">{caption}</TableCaption>
          <TableHeader>
            <TableRow>
              <TableHead className="sticky left-0 bg-card px-4 py-3">Item</TableHead>
              {fiscalYears.map((year) => (
                <TableHead key={year} className="px-4 py-3">{year}</TableHead>
              ))}
            </TableRow>
          </TableHeader>
          <TableBody>
            {rowKeys.map((key) => (
              <TableRow key={key}>
                <TableCell className="sticky left-0 bg-card px-4 py-3 font-medium text-foreground">{key.replace(/_/g, " ")}</TableCell>
                {fiscalYears.map((year) => {
                  const value = numbers?.[year]?.[key] ?? null
                  return (
                    <TableCell key={year} className="px-4 py-3 tabular-nums text-foreground">
                      {render(value, key)}
                    </TableCell>
                  )
                })}
              </TableRow>
            ))}
          </TableBody>
        </Table>
        <ScrollBar orientation="horizontal" />
      </ScrollArea>
    </SectionCard>
  )
}
