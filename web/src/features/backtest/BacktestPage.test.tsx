import { act, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { useLocation } from "react-router"
import { describe, expect, it } from "vitest"

import {
  type Answer,
  fakeApi,
  httpError,
  IDLE,
  ok,
  renderApp,
} from "@/test/fakeApi"
import { BACKTEST } from "@/test/fakeBacktest"
import { PLAN_TESTS } from "@/test/fakePlans"

const LATEST = "GET /api/backtest/latest"
const user = userEvent.setup()

function Address() {
  return <output data-testid="address">{useLocation().search}</output>
}

async function open(search = "") {
  fakeApi()
  renderApp(`/backtest${search}`, <Address />)
  await screen.findByRole("region", { name: "What to show" })
}

const table = (name: string) => screen.getByRole("table", { name })
/** The cells of every row without the header, the name first. */
const rows = (name: string) =>
  within(table(name))
    .getAllByRole("row")
    .slice(1)
    .map((row) => [...row.children].map((cell) => cell.textContent))
const names = (name: string) => rows(name).map(([first]) => first)
const choose = (group: string, name: string) =>
  user.click(
    within(screen.getByRole("radiogroup", { name: group })).getByRole("radio", {
      name,
    })
  )
const sortBy = (name: string, heading: string) =>
  user.click(within(table(name)).getByRole("button", { name: heading }))
const expectAddress = (expected: string) =>
  waitFor(() => {
    expect(screen.getByTestId("address").textContent).toBe(expected)
  })

const REFERENCES = ["Baseline (all rated stocks)", "SPY itself"]
const WARNINGS = ["Warning signs", "W1Downtrend", "W2Breakdown"]

describe("the signals", () => {
  it("are listed after the baseline and the benchmark", async () => {
    await open()
    // Without enough cases a signal comes last.
    expect(names("Signals")).toEqual([
      ...REFERENCES,
      "T1Uptrend",
      "P1Dip",
      "V1Heavy",
      "T2Cross",
      ...WARNINGS,
    ])
    expect(
      within(table("Signals"))
        .getAllByRole("columnheader")
        .map((header) => header.textContent)
    ).toEqual([
      "Signal",
      "Cases",
      "Stocks",
      "Mean",
      "vs baseline",
      "vs SPY",
      "Median",
      "Positive",
      "Beat SPY",
      "Mean largest drop",
      "SPY, same days",
    ])
    const [baseline, benchmark, uptrend] = rows("Signals")
    expect(baseline?.slice(1, 5)).toEqual([
      "12,345",
      "1,459",
      "+1.04%",
      "0.00%",
    ])
    // The benchmark is not compared with itself.
    expect([benchmark?.[5], benchmark?.[8]]).toEqual(["–", "–"])
    expect(uptrend).toEqual([
      "T1Uptrend",
      "800",
      "800",
      "+0.57%",
      "-0.47%",
      "-0.55%",
      "+0.86%",
      "54.3%",
      "47.9%",
      "-7.30%",
      "+1.12%",
    ])
  })

  it("have no figures without enough cases", async () => {
    await open()
    expect(rows("Signals")[5]).toEqual([
      "T2Cross",
      "29",
      "29",
      "fewer than 30 cases",
    ])
  })

  it("have the warning signs in a part of their own, sorted like the others", async () => {
    await open()
    const [, first, second] = rows("Signals").slice(-3)
    expect(first?.slice(0, 5)).toEqual([
      "W1Downtrend",
      "600",
      "600",
      "+2.18%",
      "+1.14%",
    ])
    expect(second?.at(-1)).toBe("fewer than 30 cases")
    expect(within(table("Signals")).getByText("W1")).toHaveClass(
      "bg-sign-warning"
    )
    expect(within(table("Signals")).getByText("T1")).toHaveClass("bg-sign-good")
    await sortBy("Signals", "Cases")
    await sortBy("Signals", "Cases")
    expect(names("Signals").slice(-3)).toEqual(WARNINGS)
    act(() => {
      screen.getByRole("button", { name: "Downtrend" }).focus()
    })
    expect(await screen.findByRole("tooltip")).toHaveTextContent(
      "Downtrend. Going down.After W1."
    )
  })

  it("have no such part in an older backtest", async () => {
    const isOld = ({ kind }: { kind: string }) => kind !== "warning"
    fakeApi({
      [LATEST]: ok({
        ...BACKTEST,
        subjects: BACKTEST.subjects.filter(isOld),
        statistics: BACKTEST.statistics.filter(({ subject }) => isOld(subject)),
      }),
    })
    renderApp("/backtest")
    await screen.findByRole("region", { name: "What to show" })
    expect(names("Signals")).toHaveLength(6)
    expect(screen.queryByText("Warning signs")).toBeNull()
  })

  it("are explained on keyboard focus", async () => {
    await open()
    act(() => {
      screen.getByRole("button", { name: "Uptrend" }).focus()
    })
    expect(await screen.findByRole("tooltip")).toHaveTextContent("Going up.")
  })

  it("are sorted by a column, then the other way, then as usual", async () => {
    await open()
    const signals = () => names("Signals").slice(2, 6)
    await sortBy("Signals", "vs baseline")
    expect(signals()).toEqual(["P1Dip", "T1Uptrend", "V1Heavy", "T2Cross"])
    expect(
      within(table("Signals")).getByRole("columnheader", {
        name: "vs baseline",
      })
    ).toHaveAttribute("aria-sort", "descending")
    await expectAddress("?sort=mean_over_baseline")
    await sortBy("Signals", "vs baseline")
    expect(signals()).toEqual(["V1Heavy", "T1Uptrend", "P1Dip", "T2Cross"])
    expect(names("Signals").slice(0, 2)).toEqual(REFERENCES)
    await expectAddress("?sort=mean_over_baseline&dir=asc")
    await sortBy("Signals", "vs baseline")
    expect(signals()).toEqual(["T1Uptrend", "P1Dip", "V1Heavy", "T2Cross"])
    await expectAddress("")
  })
})

it("lists the combinations that occurred, the most frequent first", async () => {
  await open()
  await choose("Show", "Signal groups")
  expect(names("Signal groups")).toEqual([
    ...REFERENCES,
    "No active signal",
    "Trend + Pullback + Volume",
    "Trend",
    "Volume",
  ])
  expect(
    screen.getByText("1 of 5 combinations never occurred on these days.")
  ).toBeVisible()
  await expectAddress("?show=groups")
})

describe("the rating bands", () => {
  it("are shown for the ratings with their checks", async () => {
    await open("?show=ratings")
    expect(names("Rating bands of Long-term")).toEqual([
      ...REFERENCES,
      "0 to under 10",
      "20 to under 30",
      "50 to under 60",
    ])
    expect(names("Rating bands of Medium-term").slice(2)).toEqual([
      "20 to under 30",
      "60 to under 70",
      "70 to under 80",
    ])
    const longTerm = within(screen.getByRole("region", { name: "Long-term" }))
    expect(longTerm.getByText("Not confirmed by the backtest")).toBeVisible()
    expect(longTerm.getByText("The check of long_term, 20, all.")).toBeVisible()
    expect(
      longTerm.getAllByRole("listitem").map((item) => item.textContent)
    ).toEqual([
      "-0.86By mean return: long_term, 20, all.",
      "unknownBy return over SPY: long_term, 20, all.",
    ])
  })

  it("say when a rating is confirmed", async () => {
    await open("?show=ratings")
    await choose("Sessions", "5")
    const checkOf = (name: string) =>
      within(screen.getByRole("region", { name })).getByText(
        /onfirmed by the backtest$/
      ).textContent
    expect(checkOf("Short-term")).toBe("Confirmed by the backtest")
    // The others are meant for longer: their bands are shown, but nothing is judged.
    const longTerm = screen.getByRole("region", { name: "Long-term" })
    expect(longTerm).toHaveTextContent(
      "Not checked at 5 sessions. This rating is meant for 20 and 60."
    )
    expect(names("Rating bands of Long-term")).toHaveLength(5)
    await choose("Sessions", "20")
    expect(checkOf("Long-term")).toBe("Not confirmed by the backtest")
  })

  it("have a horizon at which only one strategy is checked", async () => {
    await open("?show=ratings&horizon=60")
    expect(names("Rating bands of Long-term")).toHaveLength(5)
    expect(
      screen.queryByRole("table", { name: "Rating bands of Medium-term" })
    ).toBeNull()
    // Signals have no figures for it, so the usual horizon is shown.
    await choose("Show", "Signals")
    expect(screen.getByText(/exit at the close 20 sessions/)).toBeVisible()
    await expectAddress("")
  })
})

it("switches the horizon and the days", async () => {
  await open()
  const mean = () => rows("Signals")[0]?.[3]
  expect(mean()).toBe("+1.04%")
  expect(screen.getByText(/exit at the close 20 sessions/)).toBeVisible()
  await choose("Sessions", "5")
  expect(mean()).toBe("+11.04%")
  expect(screen.getByText(/exit at the close 5 sessions/)).toBeVisible()
  await choose("Days", "Bad days")
  expect(mean()).toBe("+51.04%")
  await choose("Days", "Good days")
  expect(mean()).toBe("+31.04%")
  await expectAddress("?horizon=5&days=market_high")
})

it("reads the address", async () => {
  await open("?show=groups&horizon=5&days=market_low&sort=cases&dir=asc")
  expect(screen.getByRole("radio", { name: "Signal groups" })).toBeChecked()
  expect(screen.getByRole("radio", { name: "5" })).toBeChecked()
  expect(screen.getByRole("radio", { name: "Bad days" })).toBeChecked()
  expect(names("Signal groups").slice(2)).toEqual([
    "Trend",
    "Trend + Pullback + Volume",
    "No active signal",
    "Volume",
  ])
})

it("may have nonsense in the address", async () => {
  await open("?show=x&horizon=7&days=y&sort=z")
  expect(names("Signals")).toHaveLength(9)
  await expectAddress("")
})

it("shows the date, the preset and all notes", async () => {
  await open()
  expect(screen.getByText(/^As of/)).toHaveTextContent(
    "As of Mon, 21 Dec 2026, preset sp1500. A case is one stock on one day. " +
      "Entry at the next session's open"
  )
  for (const kind of ["Signals", "Signal groups", "Rating bands"]) {
    await choose("Show", kind)
    for (const note of BACKTEST.notes) {
      expect(screen.getByText(note)).toBeVisible()
    }
  }
})

it("says when no backtest is stored, and shows the first one", async () => {
  let stored = false
  let status = IDLE
  fakeApi({
    [LATEST]: () => (stored ? ok(BACKTEST) : httpError(404, "None.")),
    "GET /api/scan/status": () => ok(status),
    "POST /api/scan/run": () => ok({ ...IDLE, state: "running" }),
  })
  renderApp("/backtest")
  expect(await screen.findByText("No backtest to show")).toBeVisible()
  expect(screen.getByText("None.")).toBeVisible()
  expect(screen.getByText(/The next scan run computes/)).toBeVisible()
  stored = true
  status = { ...IDLE, state: "succeeded", run_id: 2, backtest_run_id: 2 }
  await user.click(screen.getByRole("button", { name: "Run scan" }))
  expect(await screen.findByRole("table", { name: "Signals" })).toBeVisible()
})

it("says that the backtest is loading", async () => {
  fakeApi({ [LATEST]: () => new Promise<Answer>(() => undefined) })
  renderApp("/backtest")
  expect(await screen.findByText("Loading the backtest")).toBeVisible()
})

it("shows why the backtest could not be loaded, and tries again", async () => {
  fakeApi({ [LATEST]: httpError(500, "The disk is full.") })
  renderApp("/backtest")
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "The backtest could not be loadedThe disk is full."
  )
  fakeApi()
  await user.click(screen.getByRole("button", { name: "Try again" }))
  expect(await screen.findByRole("table", { name: "Signals" })).toBeVisible()
})

describe("the tests of the plans", () => {
  it("are a kind of their own, without horizon and days", async () => {
    await open("?horizon=60&days=market_low")
    await choose("Show", "Plans")
    const heading = await screen.findByRole("region", {
      name: "Short-term plan",
    })
    expect(heading).toHaveTextContent(
      "Tested from Tue, 19 Dec 2017 to Mon, 21 Dec 2026, with a cost of 0.05% per purchase and per sale."
    )
    expect(heading).toHaveTextContent(
      "The short_term plan returned less than holding on average, and its worst were milder."
    )
    expect(screen.queryByRole("radiogroup", { name: "Sessions" })).toBeNull()
    expect(screen.queryByRole("radiogroup", { name: "Days" })).toBeNull()
    await expectAddress("?show=plans&strategy=short_term")
    await choose("Strategy", "Long-term")
    expect(screen.getByRole("region", { name: "Long-term plan" })).toBeVisible()
    await expectAddress("?show=plans&strategy=long_term")
    expect(
      screen.getByText("About the test of the Long-term plan.")
    ).toBeVisible()
  })

  it("compare the plan with holding, also for any stock", async () => {
    await open("?show=plans&strategy=medium_term")
    await screen.findByRole("region", { name: "Medium-term plan" })
    expect(rows("Same purchases")).toEqual([
      [
        "With the plan",
        "97,310",
        "47.2%",
        "+0.10%",
        "-0.50%",
        "-8.1%",
        "-44.0%",
        "+9.8%",
        "+92.5%",
        "",
      ],
      [
        "Just holding 10 sessions",
        "97,310",
        "47.2%",
        "+0.24%",
        "-0.50%",
        "-10.6%",
        "-44.0%",
        "+9.8%",
        "+92.5%",
        "",
      ],
    ])
    expect(rows("The same rules in any stock").map((row) => row[1])).toEqual([
      "461,556",
      "461,556",
    ])
  })

  it("show each year of purchase, and mark too few trades", async () => {
    await open("?show=plans")
    await screen.findByRole("region", { name: "Short-term plan" })
    // The first row has the headings of the columns.
    const [, first, second, last] = rows("By year of the purchase")
    const few = ["47.2%", "+0.10%", "-0.50%", "-8.1%", "too few trades"]
    expect(first).toEqual([
      "2017",
      "12",
      ...few,
      "12",
      "47.2%",
      "+0.24%",
      "-0.50%",
      "-10.6%",
      "too few trades",
    ])
    expect(second?.slice(7)).toEqual([
      "8,000",
      "47.2%",
      "-0.31%",
      "-0.50%",
      "-12.0%",
      "",
    ])
    const none = ["0", "–", "–", "–", "–", ""]
    expect(last).toEqual(["2026", ...none, ...none])
  })

  it("tell how the trades ended and what became of the signals", async () => {
    await open("?show=plans")
    const trades = await screen.findByRole("region", {
      name: "All trades with the plan",
    })
    expect(names("All trades with the plan")).toEqual([
      "Ended",
      "Still open, at the last close",
      "Any stock: ended",
      "Any stock: still open",
    ])
    expect(trades).toHaveTextContent(
      "Ended: 13.8% at the sell level, 36.1% at the stop-loss, 50.0% at the time limit. Held 7.4 sessions on average, median 9.5. Mean result +0.014 times the risk."
    )
    expect(rows("What became of the signals")[0]).toEqual([
      "The strategy fitted",
      "97,670",
      "97,310",
      "50",
      "7",
      "300",
      "3",
      "1,437",
      "2,262",
    ])
  })

  it("say why there are none", async () => {
    fakeApi({ "GET /api/plans": httpError(404, "No test is stored.") })
    renderApp("/backtest?show=plans")
    expect(await screen.findByText("No test is stored.")).toBeVisible()
    expect(screen.getByRole("radio", { name: "Plans" })).toBeChecked()
  })

  it("say why they could not be loaded", async () => {
    fakeApi({ "GET /api/plans": httpError(500, "Broken.") })
    renderApp("/backtest?show=plans")
    expect(await screen.findByRole("alert")).toHaveTextContent("Broken.")
  })

  it("name a plan without a test", async () => {
    fakeApi({ "GET /api/plans": ok({ ...PLAN_TESTS, tests: [] }) })
    renderApp("/backtest?show=plans")
    expect(await screen.findByText("No test of this plan")).toBeVisible()
  })
})
