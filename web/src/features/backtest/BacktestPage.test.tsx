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
    expect(rows("Signals").at(-1)).toEqual([
      "T2Cross",
      "29",
      "29",
      "fewer than 30 cases",
    ])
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
    const signals = () => names("Signals").slice(2)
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
  it("are shown for both ratings with their checks", async () => {
    await open("?show=ratings")
    expect(names("Rating bands of All groups")).toEqual([
      ...REFERENCES,
      "0 to under 10",
      "20 to under 30",
      "50 to under 60",
    ])
    expect(names("Rating bands of Best entry").slice(2)).toEqual([
      "20 to under 30",
      "60 to under 70",
      "70 to under 80",
    ])
    const allGroups = within(screen.getByRole("region", { name: "All groups" }))
    expect(allGroups.getByText("Not confirmed by the backtest")).toBeVisible()
    expect(
      allGroups.getByText("The check of all_groups, 20, all.")
    ).toBeVisible()
    expect(
      allGroups.getAllByRole("listitem").map((item) => item.textContent)
    ).toEqual([
      "-0.86By mean return: all_groups, 20, all.",
      "unknownBy return over SPY: all_groups, 20, all.",
    ])
  })

  it("say when a rating is confirmed", async () => {
    await open("?show=ratings")
    await choose("Sessions", "5")
    const checkOf = (name: string) =>
      within(screen.getByRole("region", { name })).getByText(
        /onfirmed by the backtest$/
      ).textContent
    expect(checkOf("Best entry")).toBe("Confirmed by the backtest")
    expect(checkOf("All groups")).toBe("Not confirmed by the backtest")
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
  expect(names("Signals")).toHaveLength(6)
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
  expect(await screen.findByText("No backtest yet")).toBeVisible()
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
