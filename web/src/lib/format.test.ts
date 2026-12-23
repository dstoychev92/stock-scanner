import { afterEach, describe, expect, it, vi } from "vitest"

import {
  formatCount,
  formatFigure,
  formatLocalTime,
  formatScore,
  formatSessionDate,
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
