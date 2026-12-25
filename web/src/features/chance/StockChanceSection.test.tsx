import { screen, within } from "@testing-library/react"
import { expect, it, vi } from "vitest"

import { type Answer, fakeApi, httpError, ok, renderApp } from "@/test/fakeApi"
import { fakeChance, noChance } from "@/test/fakeChance"
import { stockEndpoints } from "@/test/fakeExplanations"
import { STOCKS } from "@/test/fakeStocks"

// The chart has its own tests.
vi.mock("@/features/scanner/chart/PriceChart", () => ({
  PriceChart: () => <p>the chart</p>,
}))

async function open(answer: Answer) {
  const fetchMock = fakeApi({
    "GET /api/scan/latest": ok(STOCKS),
    ...stockEndpoints(STOCKS.rows),
    "GET /api/stocks/AAA/chance": answer,
  })
  renderApp("/scanner?stock=AAA")
  const section = await screen.findByRole("region", {
    name: "Chance of gain (evidence)",
  })
  return { section, fetchMock }
}
const rows = (section: HTMLElement) =>
  within(section)
    .getAllByRole("row")
    .map((row) => [...row.children].map((cell) => cell.textContent))

it("shows each time span with its mark, its sentence and what moves it", async () => {
  const { section, fetchMock } = await open(ok(fakeChance("AAA")))
  await within(section).findByRole("table")
  // First that it is evidence and no rating.
  expect(section).toHaveTextContent(
    /^Chance of gain \(evidence\)Kept as evidence\. The check confirms it for no time span\./
  )
  expect(rows(section)).toEqual([
    ["Time span", "Chance of gain", "Normal chance", "Above normal", "Check"],
    ["Short", "52.4%", "53.4%", "-1.0", "Not confirmed"],
    [
      "The difference means nothing so far." +
        // The three largest in each direction.
        "Raise it: RSI (68.6) +1.04; Uptrend (yes) +0.50; Since the high (504) +0.40" +
        "Lower it: Return (38.6%) -0.90; Strength (unknown) -0.20",
    ],
    ["Medium", "57.0%", "54.5%", "+2.5", "Not confirmed"],
    ["It means nothing.Raise it: RSI (68.6) +0.31"],
  ])
  expect(section).toHaveTextContent(
    /The model was fitted 25 Dec 2026, .* on prices up to Mon, 21 Dec 2026\./
  )
  // No colour and no chip: it is not a rating.
  expect(within(section).queryByRole("img")).toBeNull()
  expect(
    within(section).getByRole("link", { name: "The model and its check" })
  ).toHaveAttribute("href", "/chance")
  expect(
    fetchMock.mock.calls
      .map(([request]) => new URL(request.url))
      .filter(({ pathname }) => pathname.endsWith("/chance"))
      .map(({ search }) => search)
  ).toEqual(["?scan_date=2026-12-21"])
})

it("marks a confirmed time span", async () => {
  const { section } = await open(ok(fakeChance("AAA", true)))
  await within(section).findByRole("table")
  expect(rows(section)[1]?.at(-1)).toBe("Not confirmed")
  expect(rows(section)[3]?.at(-1)).toBe("Confirmed")
})

it("says only why a stock has no chance", async () => {
  const { section } = await open(ok(noChance("AAA")))
  await within(section).findByText("This scan has no chances.")
  expect(section).toHaveTextContent(
    /^Chance of gain \(evidence\)This scan has no chances\.$/
  )
})

it("says why it could not be loaded", async () => {
  const { section } = await open(httpError(500, "Broken."))
  expect(await within(section).findByRole("alert")).toHaveTextContent(
    "The chance could not be loaded. Broken."
  )
})
