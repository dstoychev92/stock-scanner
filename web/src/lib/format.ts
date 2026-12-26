/** How numbers, dates and times are written on the screens. */

import type {
  DetailKind,
  FeatureUnit,
  FigureKind,
  FigureUnit,
} from "@/api/types"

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
const signedWholeNumber = numberFormat({
  maximumFractionDigits: 0,
  signDisplay: "exceptZero",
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
const signedThreeDecimals = numberFormat({
  minimumFractionDigits: 3,
  maximumFractionDigits: 3,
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
const threeDecimals = numberFormat({
  minimumFractionDigits: 3,
  maximumFractionDigits: 3,
})
const upToFourDecimals = numberFormat({ maximumFractionDigits: 4 })
const upToEightDecimals = numberFormat({ maximumFractionDigits: 8 })
const twoToSixDecimals = numberFormat({
  minimumFractionDigits: 2,
  maximumFractionDigits: 6,
})
// As it is typed: no separators, and every digit of the number.
const typedNumber = new Intl.NumberFormat("en-US", {
  useGrouping: false,
  maximumFractionDigits: 20,
})
const fiveDecimals = numberFormat({
  minimumFractionDigits: 5,
  maximumFractionDigits: 5,
})
const abbreviated = numberFormat(
  { notation: "compact", maximumFractionDigits: 1 },
  "en-US"
)
const inWords = numberFormat(
  {
    notation: "compact",
    compactDisplay: "long",
    maximumFractionDigits: 1,
  },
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
const plainDate = new Intl.DateTimeFormat(LOCALE, {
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

// 59.96 is still 60 with one decimal.
const RATING_FORMATS = [wholeNumber, exactlyOneDecimal, twoDecimals]

/**
 * A strategy rating where it is told whether the strategy fits. As a whole number, unless that
 * reads as if it were on the other side of `minimum`, from where on a strategy fits: 59.87, which
 * does not fit from 60 on, is "59.9".
 */
export function formatRating(
  rating: number,
  minimum: number,
  fits: boolean
): string {
  const readsRight = (text: string) => Number(text) >= minimum === fits
  const texts = RATING_FORMATS.map((format) => format(rating))
  return texts.find(readsRight) ?? texts.at(-1) ?? UNKNOWN
}

/** A rating or a part of one with its first decimal, if it has one: 59.7, 12.5, 0. */
export function formatPoints(value: number): string {
  return oneDecimal(value)
}

/** The points that a part adds to a rating: "+12.5", "0". */
export function formatAdded(points: number): string {
  return points > 0 ? `+${formatPoints(points)}` : formatPoints(points)
}

/** The change of a rating: "+8.3", "-4.2", "0.0". */
export function formatChange(value: number | null): string {
  return value === null ? DASH : signedOneDecimal(value)
}

/** The points that the news adds to a rating, a whole number: "+5", "-10". */
export function formatAdjustment(points: number): string {
  return signedWholeNumber(points)
}

/** A return, drop or difference, given as a fraction: 0.0104 as "+1.04%". */
export function formatReturn(fraction: number | null): string {
  return fraction === null ? DASH : `${signedTwoDecimals(100 * fraction)}%`
}

/** The weight of a part of a strategy, relative to the others: "2", "0.75". */
export function formatPartWeight(weight: number | null): string {
  return weight === null ? DASH : upToFourDecimals(weight)
}

/** A mean return, given in percent: -3.1 as "-3.10%". */
export function formatMeanReturn(percent: number | null): string {
  return percent === null ? DASH : `${signedTwoDecimals(percent)}%`
}

/**
 * A difference between two returns in percentage points: "+0.32". One that would read as none
 * gets another decimal, because its sign counts: "-0.004".
 */
export function formatDifference(points: number | null): string {
  if (points === null) return DASH
  const text = signedTwoDecimals(points)
  return Number(text) === 0 && points !== 0 ? signedThreeDecimals(points) : text
}

/** The uncertainty of such a difference: "±1.17". */
export function formatUncertainty(points: number): string {
  const text = twoDecimals(points)
  return `±${Number(text) === 0 && points !== 0 ? threeDecimals(points) : text}`
}

/** A share, given as a fraction: 0.5422 as "54.2%". */
export function formatShare(fraction: number | null): string {
  return fraction === null ? DASH : `${exactlyOneDecimal(100 * fraction)}%`
}

/** A distance or a bad result, given as a fraction: 0.121 as "+12.1%". */
export function formatMove(fraction: number | null): string {
  return fraction === null ? DASH : `${signedOneDecimal(100 * fraction)}%`
}

/** What a purchase or a sale costs, given as a fraction: 0.0005 as "0.05%". */
export function formatCost(fraction: number): string {
  return `${twoDecimals(100 * fraction)}%`
}

/** How many times the risk the reward is: "2.0". */
export function formatTimes(value: number): string {
  return exactlyOneDecimal(value)
}

/** A result as a multiple of the risk: "+0.014". */
export function formatRiskMultiple(value: number): string {
  return signedThreeDecimals(value)
}

/** The weight of a part of a rating, given as a fraction: 0.6 as "60%". */
export function formatWeight(fraction: number): string {
  return `${oneDecimal(100 * fraction)}%`
}

/** A correlation from -1 to 1: "+0.57", "-0.86". */
export function formatCorrelation(value: number | null): string {
  return value === null ? UNKNOWN : signedTwoDecimals(value)
}

/** A Brier score from 0 to 1: "0.243". */
export function formatBrierScore(value: number | null): string {
  return value === null ? DASH : threeDecimals(value)
}

/** A chance, given in percent: 52.4 as "52.4%". */
export function formatChance(percent: number): string {
  return `${exactlyOneDecimal(percent)}%`
}

/** The error of stated chances, whose differences are small: "0.24979". */
export function formatChanceError(value: number): string {
  return fiveDecimals(value)
}

/** The points that a value adds to a chance or takes from it: "+0.57". */
export function formatChancePoints(points: number): string {
  return signedTwoDecimals(points)
}

/** A value that the chance of gain is estimated from. */
export function formatFeature(value: number | null, unit: FeatureUnit): string {
  if (value === null) return UNKNOWN
  switch (unit) {
    case "percent":
      return formatShare(value)
    case "factor":
      return `${twoDecimals(value)} times`
    case "flag":
      return value === 0 ? "no" : "yes"
    case "sessions":
      return formatCount(value)
    case "number":
      return oneDecimal(value)
  }
}

/** 238.5 as "238.50". */
export function formatPrice(value: number | null): string {
  return value === null ? DASH : twoDecimals(value)
}

/** An amount of money or its change with the sign: "+54.00", "-1,111.67". */
export function formatGain(value: number | null): string {
  return value === null ? DASH : signedTwoDecimals(value)
}

/** A number of shares where there is little room: 7.35294118 as "7.3529". */
export function formatShares(value: number): string {
  return upToFourDecimals(value)
}

/** A number of shares with all decimals that can be typed. */
export function formatAllShares(value: number): string {
  return upToEightDecimals(value)
}

/** A price that was typed, with its decimals: 1941.5 as "1,941.50", 0.12345 as it is. */
export function formatTypedPrice(value: number): string {
  return twoToSixDecimals(value)
}

/** A number as it stands in a field of a form: 1941.5 as "1941.5". */
export function formatForField(value: number): string {
  return typedNumber.format(value)
}

/** How many times one number is another: "0.53", "3.31". */
export function formatRatio(value: number): string {
  return twoDecimals(value)
}

/** 1234567 as "1.2M". */
export function formatVolume(value: number | null): string {
  return value === null ? DASH : abbreviated(value)
}

/** An amount of money in words: 3401234567890 as "3.4 trillion USD". */
export function formatUsd(value: number): string {
  return `${inWords(value)} USD`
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

/** A figure of a company; `isLoss` marks one without a value because of a loss. */
export function formatCompanyFigure(
  value: number | null,
  unit: FigureUnit,
  isLoss = false
): string {
  if (isLoss) return "loss"
  if (value === null) return DASH
  switch (unit) {
    case "percent":
      return formatShare(value / 100)
    case "share":
      return formatShare(value)
    case "sign":
      return value > 0 ? "positive" : value < 0 ? "negative" : "zero"
    case "multiple":
      return twoDecimals(value)
  }
}

/** "1 session", "12 sessions". */
export function formatSessionCount(sessions: number): string {
  return `${formatCount(sessions)} ${sessions === 1 ? "session" : "sessions"}`
}

/** How far a session is away: "in 1 session", "in 12 sessions". */
export function formatSessionsAway(sessions: number): string {
  return `in ${formatSessionCount(sessions)}`
}

/** A session date such as "2026-12-21" as "Mon, 21 Dec 2026". */
export function formatSessionDate(isoDate: string): string {
  return sessionDate.format(new Date(`${isoDate}T00:00:00Z`))
}

/** A date that need not be a session: "2026-09-30" as "30 Sep 2026". */
export function formatDate(isoDate: string): string {
  return plainDate.format(new Date(`${isoDate}T00:00:00Z`))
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
