/** How numbers, dates and times are written on the screens. */

import type { FigureKind } from "@/api/types"

export const UNKNOWN = "unknown"

const LOCALE = "en-GB"
const wholeNumber = new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 0 })
const twoDecimals = new Intl.NumberFormat(LOCALE, {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
})
// A session date has no time zone; UTC keeps it on the same day everywhere.
const sessionDate = new Intl.DateTimeFormat(LOCALE, {
  weekday: "short",
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "UTC",
})
const localTime = new Intl.DateTimeFormat(LOCALE, {
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
})

/** 1320 as "1,320". */
export function formatCount(value: number): string {
  return wholeNumber.format(value)
}

/** A score or rating from 0 to 100, as a whole number. */
export function formatScore(value: number | null): string {
  return value === null ? UNKNOWN : wholeNumber.format(value)
}

/** A session date such as "2026-12-21" as "Mon, 21 Dec 2026". */
export function formatSessionDate(isoDate: string): string {
  return sessionDate.format(new Date(`${isoDate}T00:00:00Z`))
}

/** A moment in the time zone of this computer. */
export function formatLocalTime(isoTime: string): string {
  return localTime.format(new Date(isoTime))
}

/** A raw figure of the market conditions. */
export function formatFigure(
  value: number | boolean | null | undefined,
  kind: FigureKind
): string {
  if (value === null || value === undefined) return UNKNOWN
  if (typeof value === "boolean") return value ? "yes" : "no"
  switch (kind) {
    case "percent":
      return `${wholeNumber.format(value)}%`
    case "level":
      return twoDecimals.format(value)
    default:
      return formatCount(value)
  }
}
