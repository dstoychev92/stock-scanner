/** How numbers, dates and times are written on the screens. */

import type { DetailKind, FigureKind } from "@/api/types"

export const UNKNOWN = "unknown"

const LOCALE = "en-GB"
// Beyond this, decimals are only errors of binary arithmetic: 62.49999999999999 is 62.5.
const EXACT_DECIMALS = 9

/**
 * The one rounding rule of the app: halves go up, for negative numbers down (away from
 * zero). `rounded` in `stock_scanner/numeric.py` does the same for the command line.
 */
function numberFormat(options: Intl.NumberFormatOptions, locale = LOCALE) {
  const format = new Intl.NumberFormat(locale, {
    ...options,
    roundingMode: "halfExpand",
  })
  return (value: number) => format.format(Number(value.toFixed(EXACT_DECIMALS)))
}

const wholeNumber = numberFormat({
  maximumFractionDigits: 0,
  signDisplay: "negative",
})
const twoDecimals = numberFormat({
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
})
const oneDecimal = numberFormat({ maximumFractionDigits: 1 })
const signedOneDecimal = numberFormat({
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
  signDisplay: "exceptZero",
})
const signedTwoDecimals = numberFormat({
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
  signDisplay: "exceptZero",
})
const exactlyOneDecimal = numberFormat({
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
  signDisplay: "negative",
})
const abbreviated = numberFormat(
  { notation: "compact", maximumFractionDigits: 1 },
  "en-US"
)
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
  return wholeNumber(value)
}

/** A score or rating from 0 to 100, as a whole number. */
export function formatScore(value: number | null): string {
  return value === null ? UNKNOWN : wholeNumber(value)
}

/** A rating or a part of one with its first decimal, if it has one: 59.7, 12.5, 0. */
export function formatPoints(value: number): string {
  return oneDecimal(value)
}

/** The change of a rating: "+8.3", "-4.2", "0.0". */
export function formatChange(value: number | null): string {
  return value === null ? DASH : signedOneDecimal(value)
}

/** A return, drop or difference, given as a fraction: 0.0104 as "+1.04%". */
export function formatReturn(fraction: number | null): string {
  return fraction === null ? DASH : `${signedTwoDecimals(100 * fraction)}%`
}

/** A share, given as a fraction: 0.5422 as "54.2%". */
export function formatShare(fraction: number | null): string {
  return fraction === null ? DASH : `${exactlyOneDecimal(100 * fraction)}%`
}

/** A correlation from -1 to 1: "+0.57", "-0.86". */
export function formatCorrelation(value: number | null): string {
  return value === null ? UNKNOWN : signedTwoDecimals(value)
}

/** 238.5 as "238.50". */
export function formatPrice(value: number | null): string {
  return value === null ? DASH : twoDecimals(value)
}

/** 1234567 as "1.2M". */
export function formatVolume(value: number | null): string {
  return value === null ? DASH : abbreviated(value)
}

/** A value behind the signals. */
export function formatDetail(
  value: number | boolean | null | undefined,
  kind: DetailKind
): string {
  if (value === null || value === undefined) return DASH
  if (typeof value === "boolean") return value ? "yes" : "no"
  return kind === "number" && Math.abs(value) >= ABBREVIATE_FROM
    ? abbreviated(value)
    : twoDecimals(value)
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
      return `${wholeNumber(value)}%`
    case "level":
      return twoDecimals(value)
    default:
      return formatCount(value)
  }
}
