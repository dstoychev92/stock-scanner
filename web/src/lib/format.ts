/** How numbers, dates and times are written on the screens. */

import type { DetailKind, FigureKind } from "@/api/types"

export const UNKNOWN = "unknown"

const LOCALE = "en-GB"
const wholeNumber = new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 0 })
const twoDecimals = new Intl.NumberFormat(LOCALE, {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
})
const oneDecimal = new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 1 })
const signedOneDecimal = new Intl.NumberFormat(LOCALE, {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
  signDisplay: "exceptZero",
})
const abbreviated = new Intl.NumberFormat("en-US", {
  notation: "compact",
  maximumFractionDigits: 1,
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

/** Stands for an unknown value where there is no room for a word. */
export const DASH = "–"

// Longer numbers are abbreviated where their exact value says nothing.
const ABBREVIATE_FROM = 100_000

/** 1320 as "1,320". */
export function formatCount(value: number): string {
  return wholeNumber.format(value)
}

/** A score or rating from 0 to 100, as a whole number. */
export function formatScore(value: number | null): string {
  return value === null ? UNKNOWN : wholeNumber.format(value)
}

/** A rating or a part of one with its first decimal, if it has one: 59.7, 12.5, 0. */
export function formatPoints(value: number): string {
  return oneDecimal.format(value)
}

/** The change of a rating: "+8.3", "-4.2", "0.0". */
export function formatChange(value: number | null): string {
  return value === null ? DASH : signedOneDecimal.format(value)
}

/** 238.5 as "238.50". */
export function formatPrice(value: number | null): string {
  return value === null ? DASH : twoDecimals.format(value)
}

/** 1234567 as "1.2M". */
export function formatVolume(value: number | null): string {
  return value === null ? DASH : abbreviated.format(value)
}

/** A value behind the signals. */
export function formatDetail(
  value: number | boolean | null | undefined,
  kind: DetailKind
): string {
  if (value === null || value === undefined) return DASH
  if (typeof value === "boolean") return value ? "yes" : "no"
  return kind === "number" && Math.abs(value) >= ABBREVIATE_FROM
    ? abbreviated.format(value)
    : twoDecimals.format(value)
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
