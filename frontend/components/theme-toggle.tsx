"use client"

import { MoonStarIcon, SunMediumIcon } from "lucide-react"
import { useTheme } from "next-themes"

import { Button } from "@/components/ui/button"

export function ThemeToggle() {
  const { resolvedTheme, setTheme } = useTheme()
  const nextTheme = resolvedTheme === "dark" ? "light" : "dark"

  return (
    <Button
      type="button"
      variant="outline"
      size="sm"
      className="rounded-full bg-background/85 shadow-sm backdrop-blur supports-[backdrop-filter]:bg-background/75"
      onClick={() => setTheme(nextTheme)}
      aria-label="Toggle color theme"
    >
      <SunMediumIcon className="size-4 rotate-0 scale-100 transition-all dark:-rotate-90 dark:scale-0" />
      <MoonStarIcon className="absolute size-4 rotate-90 scale-0 transition-all dark:rotate-0 dark:scale-100" />
      <span className="sr-only">Toggle color theme</span>
      <span className="pl-2">Theme</span>
    </Button>
  )
}
