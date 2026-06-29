import * as React from "react"

import { ThemeToggle } from "@/components/theme-toggle"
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
        "relative min-h-svh bg-background [background-image:var(--page-shell-background)]",
        className,
      )}
      {...props}
    >
      <div className="pointer-events-none absolute inset-x-0 top-0 z-20">
        <div className="mx-auto flex max-w-7xl justify-end px-4 pt-4 md:px-6 md:pt-6">
          <div className="pointer-events-auto">
            <ThemeToggle />
          </div>
        </div>
      </div>
      <div className={cn("mx-auto flex max-w-7xl flex-col gap-8 px-4 py-6 md:px-6 md:py-8 lg:gap-10 lg:py-10", contentClassName)}>{children}</div>
    </main>
  )
}

export function SectionCard({ title, description, actions, children, className, contentClassName, ...props }: SectionCardProps) {
  return (
    <Card className={cn("border-border/70 bg-card/92 shadow-lg shadow-primary/[0.04] backdrop-blur-sm", className)} {...props}>
      {title || description || actions ? (
        <CardHeader className="gap-5 pb-1">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="flex min-w-0 max-w-3xl flex-col gap-2">
              {title ? <CardTitle className="text-lg font-semibold leading-tight sm:text-[1.15rem]">{title}</CardTitle> : null}
              {description ? <CardDescription className="text-sm leading-7 text-muted-foreground/90">{description}</CardDescription> : null}
            </div>
            {actions ? <div className="flex flex-wrap items-center gap-2.5 self-start sm:self-auto">{actions}</div> : null}
          </div>
        </CardHeader>
      ) : null}
      <CardContent className={cn("flex flex-col gap-6 pt-1", contentClassName)}>{children}</CardContent>
    </Card>
  )
}

export function MetricCard({ label, value, hint, aside, className, ...props }: MetricCardProps) {
  return (
    <Card className={cn("min-h-[8.75rem] border-border/60 bg-card/88 shadow-none", className)} {...props}>
      <CardHeader className="gap-4 pb-2">
        <div className="flex items-start justify-between gap-3">
          <CardDescription className="pr-2 text-[0.7rem] font-semibold uppercase tracking-[0.18em] leading-5 text-muted-foreground/90">{label}</CardDescription>
          {aside}
        </div>
        <CardTitle className="text-[1.35rem] font-semibold leading-tight [overflow-wrap:anywhere] sm:text-[1.55rem]">{value}</CardTitle>
        {hint ? <CardDescription className="text-sm leading-6 text-muted-foreground/90">{hint}</CardDescription> : null}
      </CardHeader>
    </Card>
  )
}