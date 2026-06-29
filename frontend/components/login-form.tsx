"use client"

import { startTransition, useMemo, useState } from "react"
import { useRouter } from "next/navigation"
import { ArrowRightIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card"
import { Field, FieldDescription, FieldGroup, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { InputGroup, InputGroupAddon, InputGroupInput, InputGroupText } from "@/components/ui/input-group"
import { Spinner } from "@/components/ui/spinner"
import { cn } from "@/lib/utils"

const TICKER_PATTERN = /^[A-Z.-]{1,10}$/

export function LoginForm({ className, ...props }: React.ComponentProps<"div">) {
  const router = useRouter()
  const [ticker, setTicker] = useState("")
  const [years, setYears] = useState(5)
  const [submitting, setSubmitting] = useState(false)
  const [touched, setTouched] = useState({ ticker: false, years: false })

  const normalizedTicker = ticker.trim().toUpperCase()
  const tickerValid = TICKER_PATTERN.test(normalizedTicker)
  const yearsValid = Number.isFinite(years) && years >= 1 && years <= 10
  const formValid = tickerValid && yearsValid

  const tickerError = useMemo(() => {
    if (!touched.ticker || tickerValid || normalizedTicker.length === 0) return null
    return "Use 1-10 uppercase ticker characters. Dots and hyphens are allowed."
  }, [normalizedTicker.length, tickerValid, touched.ticker])

  const yearsError = useMemo(() => {
    if (!touched.years || yearsValid) return null
    return "Forecast horizon must stay between 1 and 10 years."
  }, [touched.years, yearsValid])

  return (
    <div className={cn("flex flex-col gap-6", className)} {...props}>
      <Card className="border-border/70 bg-card/95 shadow-xl shadow-primary/5 backdrop-blur">
        <CardHeader className="gap-3 px-8 pt-10 pb-6">
          <CardTitle className="font-serif text-4xl tracking-tight md:text-[3rem]">Three-Statement Model</CardTitle>
          <CardDescription className="text-base leading-7 sm:text-lg">Build a filing-backed model in one step.</CardDescription>
        </CardHeader>
        <CardContent className="px-8 pb-9">
          <form
            id="landing-login-form"
            className="flex flex-col gap-7"
            onSubmit={(event) => {
              event.preventDefault()
              setTouched({ ticker: true, years: true })
              if (!formValid || submitting) return
              setSubmitting(true)
              startTransition(() => {
                router.push(`/workspace?ticker=${encodeURIComponent(normalizedTicker)}&years=${years}&autostart=1`)
              })
            }}
          >
            <FieldGroup className="gap-6">
              <Field data-invalid={!!tickerError || undefined}>
                <FieldLabel htmlFor="ticker">Ticker</FieldLabel>
                <Input
                  id="ticker"
                  value={ticker}
                  onBlur={() => setTouched((current) => ({ ...current, ticker: true }))}
                  onChange={(event) => setTicker(event.target.value.toUpperCase())}
                  placeholder="e.g., AAPL"
                  maxLength={10}
                  className="h-11 text-base"
                  aria-invalid={!!tickerError}
                  required
                />
                {tickerError ? <FieldDescription>{tickerError}</FieldDescription> : null}
              </Field>
              <Field data-invalid={!!yearsError || undefined}>
                <FieldLabel htmlFor="forecast-horizon">Forecast horizon</FieldLabel>
                <InputGroup className="h-11">
                  <InputGroupInput
                    id="forecast-horizon"
                    type="number"
                    min={1}
                    max={10}
                    value={years}
                    onBlur={() => setTouched((current) => ({ ...current, years: true }))}
                    onChange={(event) => setYears(Math.max(1, Math.min(10, Number(event.target.value) || 1)))}
                    className="text-base"
                    aria-invalid={!!yearsError}
                  />
                  <InputGroupAddon align="inline-end">
                    <InputGroupText>years</InputGroupText>
                  </InputGroupAddon>
                </InputGroup>
                {yearsError ? <FieldDescription>{yearsError}</FieldDescription> : null}
              </Field>
            </FieldGroup>
          </form>
        </CardContent>
        <CardFooter className="flex-col items-stretch gap-3 px-8 py-5">
          <CardDescription className="leading-6">
            The build uses company filings and may take a moment.
          </CardDescription>
          <Button type="submit" form="landing-login-form" size="lg" className="h-11 w-full" disabled={!formValid || submitting}>
            Open workbench
            {submitting ? <Spinner /> : <ArrowRightIcon data-icon="inline-end" />}
          </Button>
        </CardFooter>
      </Card>
    </div>
  )
}
