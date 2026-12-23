import { afterEach, describe, expect, it, vi } from "vitest"

import {
  formatChange,
  formatCount,
  formatDetail,
  formatFigure,
  formatLocalTime,
  formatPoints,
  formatPrice,
  formatScore,
  formatSessionDate,
  formatVolume,
} from "./format"

afterEach(() => {
  vi.unstubAllEnvs()
})

describe("format", () => {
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

  it("writes ratings, changes and prices", () => {
    expect(formatPoints(59.72)).toBe("59.7")
    expect(formatPoints(12.5)).toBe("12.5")
    expect(formatPoints(0)).toBe("0")
    expect(formatChange(8.33)).toBe("+8.3")
    expect(formatChange(-4.25)).toBe("-4.3")
    expect(formatChange(-0.01)).toBe("0.0")
    expect(formatChange(null)).toBe("–")
    expect(formatPrice(1250.5)).toBe("1,250.50")
    expect(formatPrice(null)).toBe("–")
    expect(formatVolume(1_234_567)).toBe("1.2M")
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
