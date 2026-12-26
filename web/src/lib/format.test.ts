import { afterEach, describe, expect, it, vi } from "vitest"

import {
  formatAdjustment,
  formatBrierScore,
  formatChange,
  formatCorrelation,
  formatCount,
  formatDetail,
  formatDifference,
  formatFigure,
  formatMeanReturn,
  formatPartWeight,
  formatUncertainty,
  formatLocalTime,
  formatPoints,
  formatPrice,
  formatRating,
  formatReturn,
  formatScore,
  formatSessionDate,
  formatShare,
  formatUsd,
  formatVolume,
} from "./format"

afterEach(() => {
  vi.unstubAllEnvs()
})

describe("a rating beside the limit from where on a strategy fits", () => {
  it.each([
    [59.87, false, "59.9"],
    [59.5, false, "59.5"],
    [59.49, false, "59"],
    // With one decimal it would still read as 60.
    [59.96, false, "59.96"],
    [60, true, "60"],
    [60.4, true, "60"],
    [100, true, "100"],
    [0, false, "0"],
  ])("%d, fitting: %s, is %s", (rating, fits, text) => {
    expect(formatRating(rating, 60, fits)).toBe(text)
  })

  it("follows the API for a limit between whole numbers", () => {
    expect(formatRating(62.4, 62.5, false)).toBe("62")
    expect(formatRating(62.6, 62.5, true)).toBe("63")
    expect(formatRating(62.5, 62.8, false)).toBe("62.5")
  })
})

describe("format", () => {
  it("writes differences in points so that their sign is never lost", () => {
    expect(formatDifference(-2.394)).toBe("-2.39")
    expect(formatDifference(0.319)).toBe("+0.32")
    expect(formatDifference(-0.004)).toBe("-0.004")
    expect(formatDifference(0)).toBe("0.00")
    expect(formatDifference(null)).toBe("–")
    expect(formatUncertainty(1.171)).toBe("±1.17")
    expect(formatUncertainty(0.002)).toBe("±0.002")
  })

  it("writes weights of parts and mean returns", () => {
    expect(formatPartWeight(2)).toBe("2")
    expect(formatPartWeight(0.75)).toBe("0.75")
    expect(formatPartWeight(null)).toBe("–")
    expect(formatMeanReturn(-3.1)).toBe("-3.10%")
    expect(formatMeanReturn(null)).toBe("–")
  })

  it("writes Brier scores with three decimals", () => {
    expect(formatBrierScore(0.2425)).toBe("0.243")
    expect(formatBrierScore(0)).toBe("0.000")
  })

  it("writes counts and scores", () => {
    expect(formatCount(1320)).toBe("1,320")
    expect(formatScore(55.5)).toBe("56")
    expect(formatScore(0)).toBe("0")
    expect(formatScore(null)).toBe("unknown")
  })

  it("writes figures by their kind", () => {
    expect(formatFigure(42.6, "percent")).toBe("43%")
    expect(formatFigure(1200, "count")).toBe("1,200")
    expect(formatFigure(15.3, "level")).toBe("15.30")
    expect(formatFigure(true, "flag")).toBe("yes")
    expect(formatFigure(false, "flag")).toBe("no")
    expect(formatFigure(null, "level")).toBe("unknown")
    expect(formatFigure(undefined, "level")).toBe("unknown")
  })

  it("writes amounts of money in words", () => {
    expect(formatUsd(3_401_234_567_890)).toBe("3.4 trillion USD")
    expect(formatUsd(3_450_000_000_000)).toBe("3.5 trillion USD")
    expect(formatUsd(1_650_000_000)).toBe("1.7 billion USD")
    expect(formatUsd(999_960_000)).toBe("1 billion USD")
    expect(formatUsd(48_000_000)).toBe("48 million USD")
  })

  it("writes ratings, changes and prices", () => {
    expect(formatPoints(59.72)).toBe("59.7")
    expect(formatPoints(12.5)).toBe("12.5")
    expect(formatPoints(0)).toBe("0")
    expect(formatChange(8.33)).toBe("+8.3")
    expect(formatChange(-4.25)).toBe("-4.3")
    expect(formatChange(-0.01)).toBe("0.0")
    expect(formatChange(null)).toBe("–")
    expect(formatAdjustment(5)).toBe("+5")
    expect(formatAdjustment(-10)).toBe("-10")
    expect(formatPrice(1250.5)).toBe("1,250.50")
    expect(formatPrice(null)).toBe("–")
    expect(formatVolume(1_234_567)).toBe("1.2M")
  })

  // The same values are in `tests/test_numeric.py`.
  it.each([
    [62.5, "63", "+62.5"],
    [81.25, "81", "+81.3"],
    [0.05, "0", "+0.1"],
    [62.49999999999999, "63", "+62.5"],
    [81.24999999999999, "81", "+81.3"],
    [62.49, "62", "+62.5"],
    [81.249, "81", "+81.2"],
    [-4.25, "-4", "-4.3"],
    [-0.01, "0", "0.0"],
  ])("rounds halves up: %d", (value, whole, oneDecimal) => {
    expect(formatScore(value)).toBe(whole)
    expect(formatChange(value)).toBe(oneDecimal)
  })

  // The same values are in `tests/test_numeric.py`.
  it.each([
    [0.03125, "+3.13%", "3.1%"],
    [-0.00125, "-0.13%", "-0.1%"],
    [0.010049999999999998, "+1.01%", "1.0%"],
    [0.5425, "+54.25%", "54.3%"],
    [-0.00001, "0.00%", "0.0%"],
    [-0.073, "-7.30%", "-7.3%"],
    [0, "0.00%", "0.0%"],
  ])("writes fractions as percentages: %d", (value, asReturn, asShare) => {
    expect(formatReturn(value)).toBe(asReturn)
    expect(formatShare(value)).toBe(asShare)
  })

  it("writes unknown percentages and correlations", () => {
    expect(formatReturn(null)).toBe("–")
    expect(formatShare(null)).toBe("–")
    expect(formatCorrelation(0.5714285)).toBe("+0.57")
    expect(formatCorrelation(-0.857142)).toBe("-0.86")
    expect(formatCorrelation(1)).toBe("+1.00")
    expect(formatCorrelation(null)).toBe("unknown")
  })

  it("writes details by their kind", () => {
    expect(formatDetail(229.054, "price")).toBe("229.05")
    expect(formatDetail(250_000, "price")).toBe("250,000.00")
    expect(formatDetail(0.584, "number")).toBe("0.58")
    expect(formatDetail(-270_721_900, "number")).toBe("-270.7M")
    expect(formatDetail(false, "flag")).toBe("no")
    expect(formatDetail(null, "flag")).toBe("–")
    expect(formatDetail(undefined, "price")).toBe("–")
  })

  it("keeps a session date on its day in every time zone", () => {
    for (const zone of ["Pacific/Honolulu", "Europe/Sofia"]) {
      vi.stubEnv("TZ", zone)
      expect(formatSessionDate("2026-12-21")).toBe("Mon, 21 Dec 2026")
    }
  })

  it("writes a moment in local time", () => {
    const moment = "2026-12-23T22:44:00Z"
    const local = new Date(moment)
    const text = formatLocalTime(moment)
    expect(text).toContain(String(local.getDate()))
    expect(text).toContain(`${String(local.getHours()).padStart(2, "0")}:44`)
  })
})
