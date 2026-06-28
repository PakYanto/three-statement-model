import * as React from "react"

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { cn } from "@/lib/utils"

type PageShellProps = React.ComponentProps<"main"> & {
  contentClassName?: string
}

type SectionCardProps = React.ComponentProps<typeof Card> & {
  title?: React.ReactNode
  description?: React.ReactNode
  actions?: React.ReactNode
  contentClassName?: string
}

type MetricCardProps = React.ComponentProps<typeof Card> & {
  label: React.ReactNode
  value: React.ReactNode
  hint?: React.ReactNode
  aside?: React.ReactNode
}

export function PageShell({ className, contentClassName, children, ...props }: PageShellProps) {
  return (
    <main
      className={cn(
        "min-h-svh bg-[radial-gradient(circle_at_top,rgba(15,23,42,0.05),transparent_28%),linear-gradient(180deg,#fbfdff_0%,#f8fafc_42%,#f1f5f9_100%)]",
        className,
      )}
      {...props}
    >
      <div className={cn("mx-auto flex max-w-7xl flex-col gap-6 px-4 py-6 md:px-6 md:py-8", contentClassName)}>{children}</div>
    </main>
  )
}

export function SectionCard({ title, description, actions, children, className, contentClassName, ...props }: SectionCardProps) {
  return (
    <Card className={cn("border-border/70 shadow-sm", className)} {...props}>
      {title || description || actions ? (
        <CardHeader className="gap-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="flex min-w-0 flex-col gap-1">
              {title ? <CardTitle className="text-base sm:text-lg">{title}</CardTitle> : null}
              {description ? <CardDescription className="max-w-3xl text-sm leading-6">{description}</CardDescription> : null}
            </div>
            {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
          </div>
        </CardHeader>
      ) : null}
      <CardContent className={cn("flex flex-col gap-5", contentClassName)}>{children}</CardContent>
    </Card>
  )
}

export function MetricCard({ label, value, hint, aside, className, ...props }: MetricCardProps) {
  return (
    <Card className={cn("border-border/60 shadow-none", className)} {...props}>
      <CardHeader className="gap-3 pb-3">
        <div className="flex items-start justify-between gap-3">
          <CardDescription className="text-xs font-medium uppercase tracking-[0.16em]">{label}</CardDescription>
          {aside}
        </div>
        <CardTitle className="text-base font-semibold leading-tight sm:text-lg">{value}</CardTitle>
        {hint ? <CardDescription className="text-sm leading-6">{hint}</CardDescription> : null}
      </CardHeader>
    </Card>
  )
}
