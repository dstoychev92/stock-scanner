import { screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { useLocation } from "react-router"
import { afterEach, beforeEach, expect, it, vi } from "vitest"

import type { Alert } from "@/api/types"
import {
  ALL_QUIET,
  fakeAlerts,
  LOG,
  NO_ALERTS,
  SOME_ALERTS,
} from "@/test/fakeAlerts"
import { type Answer, fakeApi, httpError, ok, renderApp } from "@/test/fakeApi"

const user = userEvent.setup()
const LIST = "GET /api/alerts"

const log = vi.spyOn(console, "log")
const warn = vi.spyOn(console, "warn")
const error = vi.spyOn(console, "error")

beforeEach(() => {
  for (const spy of [log, warn, error]) spy.mockClear()
})

// The portfolio is private: nothing of it goes where others may see it.
afterEach(() => {
  expect(document.title).toBe("")
  for (const spy of [log, warn, error]) expect(spy).not.toHaveBeenCalled()
})

function Address() {
  const { pathname, search } = useLocation()
  return <output data-testid="address">{pathname + search}</output>
}
const address = () => screen.getByTestId("address").textContent

/** A server that keeps the marks. */
function open(path = "/alerts", endpoints: Parameters<typeof fakeApi>[0] = {}) {
  let alerts: Alert[] = SOME_ALERTS
  const mark = (id: number | null, seen: boolean) => () => {
    alerts = alerts.map((alert) =>
      id === null || alert.id === id
        ? { ...alert, seen_at: seen ? "2026-12-21T10:00:00Z" : null }
        : alert
    )
    return ok(fakeAlerts(alerts).counts)
  }
  const fetchMock = fakeApi({
    [LIST]: () => ok(fakeAlerts(alerts)),
    "GET /api/alerts/count": () => ok(fakeAlerts(alerts).counts),
    "GET /api/alerts/log": ok(LOG),
    "PUT /api/alerts/seen": mark(null, true),
    "PUT /api/alerts/6/seen": mark(6, true),
    "DELETE /api/alerts/6/seen": mark(6, false),
    ...endpoints,
  })
  renderApp(path, <Address />)
  return fetchMock
}

const main = () => within(screen.getByRole("main"))
const stock = async (ticker: string) =>
  within(await screen.findByRole("region", { name: ticker }))
const stocks = () =>
  main()
    .getAllByRole("list", { name: /^Alerts of/ })
    .map((list) => list.getAttribute("aria-label")?.slice("Alerts of ".length))
const shown = () =>
  main()
    .queryAllByRole("listitem", { name: /./ })
    .map((item) => item.getAttribute("aria-label"))
const navigation = () =>
  within(screen.getByRole("navigation")).getByRole("link", { name: /^Alerts/ })

it("says that nothing is held, and leads to the portfolio", async () => {
  open("/alerts", { [LIST]: ok(NO_ALERTS) })
  expect(await screen.findByText(/No position is open\./)).toBeVisible()
  expect(
    screen.getByRole("link", { name: "Open the Portfolio" })
  ).toHaveAttribute("href", "/portfolio")
  expect(screen.getByText("Decision support, not advice.")).toBeVisible()
  expect(screen.queryByRole("button", { name: /Mark all/ })).toBeNull()
})

it("says that there is no alert, and what was not checked", async () => {
  open("/alerts", { [LIST]: ok(ALL_QUIET) })
  expect(await screen.findByText(/There is no current alert\./)).toBeVisible()
  const quiet = within(
    screen.getByRole("region", { name: "Stocks without a current alert" })
  )
  expect(quiet.getByText("FFF")).toBeVisible()
  expect(
    quiet.getByText("Not checked: Earnings report soon. No date is known.")
  ).toBeVisible()
  // A position is open, so there is nothing to do in the Portfolio.
  expect(screen.queryByRole("link", { name: "Open the Portfolio" })).toBeNull()
})

it("says once what was not checked for any stock", async () => {
  open()
  await stock("AAA")
  expect(
    main().getAllByText(/No text by an AI model is stored\./)
  ).toHaveLength(1)
  expect(
    main().getByText(/^Not checked for any stock: Negative news\./)
  ).toBeVisible()
})

it("says that it is loading", async () => {
  open("/alerts", { [LIST]: () => new Promise<Answer>(() => undefined) })
  expect(await screen.findByText("Loading the alerts")).toBeVisible()
})

it("says why the alerts could not be loaded", async () => {
  open("/alerts", { [LIST]: httpError(500, "The file is locked.") })
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "The alerts could not be loaded" + "The file is locked."
  )
})

it("says when the alerts are older than the scan", async () => {
  open("/alerts", {
    [LIST]: ok({ ...fakeAlerts(SOME_ALERTS), notice: "Checked earlier." }),
  })
  expect(await screen.findByText("Checked earlier.")).toBeVisible()
})

it("groups the alerts by stock, the highest unseen level and newest first", async () => {
  open()
  const own = await stock("AAA")
  // The serious alert of CCC is seen, so its notice decides.
  expect(stocks()).toEqual(["EEE", "AAA", "CCC", "DDD"])
  expect(
    within(own.getByRole("list", { name: "Alerts of AAA" }))
      .getAllByRole("listitem")
      .map((item) => item.getAttribute("aria-label"))
  ).toEqual(["Stop-loss reached", "New warning sign"])
  expect(own.getByRole("link", { name: "Open the position" })).toHaveAttribute(
    "href",
    "/portfolio/11"
  )
  expect(
    own.getByText(
      "Not checked: Rating fell sharply, Uptrend lost. Recorded after the fact."
    )
  ).toBeVisible()
})

it("shows an alert in the words of the API", async () => {
  open()
  const own = await stock("AAA")
  const [stop, sign] = within(
    own.getByRole("list", { name: "Alerts of AAA" })
  ).getAllByRole("listitem")
  expect(stop).toHaveTextContent("Serious")
  expect(stop).toHaveTextContent("The stop-loss of 95.00 was reached.")
  expect(stop).toHaveTextContent(
    "SuggestedConsider selling: the trade ends at its stop-loss."
  )
  expect(stop).toHaveTextContent(
    "Happened on 8 Dec 2026, first logged with the scan of 9 Dec 2026"
  )
  expect(stop).toHaveTextContent("Not marked as seen")
  expect(sign).toHaveTextContent(
    "In the past, 20 sessions after this sign: +0.30%, 400 cases."
  )
})

it("has the alert about the market apart, before the stocks", async () => {
  open()
  const market = await screen.findByRole("region", { name: "The whole market" })
  expect(market).toHaveTextContent("Weak market")
  const [first] = main().getAllByRole("region", { name: /market|^[A-F]{3}$/ })
  expect(first).toBe(market)
})

it("marks no plan event like trouble", async () => {
  open()
  const own = await stock("DDD")
  expect(own.getAllByText("Plan event")[0]).toBeVisible()
  expect(own.queryByTestId("warning-mark")).toBeNull()
})

it("shows the counts of the API", async () => {
  open()
  const counts = await screen.findByLabelText("Not marked as seen", {
    selector: "dl",
  })
  expect(counts).toHaveTextContent(
    "Not marked as seen6Serious2Warning1Notice2Plan event1"
  )
  expect(navigation()).toHaveTextContent(
    "Alerts6 not marked as seen, serious ones among them"
  )
})

it("marks an alert at once, in its place, and takes the mark away", async () => {
  open()
  const own = await stock("EEE")
  await user.click(own.getByRole("button", { name: /^Mark as seen/ }))
  const undo = await own.findByRole("button", { name: /^Mark as not seen/ })
  expect(stocks()).toEqual(["EEE", "AAA", "CCC", "DDD"])
  await waitFor(() => {
    expect(navigation()).toHaveTextContent("Alerts5")
  })
  await waitFor(() => {
    expect(undo).toBeEnabled()
  })
  await user.click(undo)
  expect(
    await own.findByRole("button", { name: /^Mark as seen/ })
  ).toBeVisible()
  await waitFor(() => {
    expect(navigation()).toHaveTextContent("Alerts6")
  })
})

it("shows a mark before the server answers", async () => {
  open("/alerts", {
    "PUT /api/alerts/6/seen": () => new Promise<Answer>(() => undefined),
  })
  const own = await stock("EEE")
  await user.click(own.getByRole("button", { name: /^Mark as seen/ }))
  expect(
    await own.findByRole("button", { name: /^Mark as not seen/ })
  ).toBeDisabled()
  // Counted by the server only.
  expect(navigation()).toHaveTextContent("Alerts6")
})

it("restores the alert when a mark fails, and says why", async () => {
  open("/alerts", {
    "PUT /api/alerts/6/seen": httpError(500, "The file is locked."),
  })
  const own = await stock("EEE")
  await user.click(own.getByRole("button", { name: /^Mark as seen/ }))
  expect(await own.findByRole("alert")).toHaveTextContent(
    "The mark could not be changed. The file is locked."
  )
  expect(own.getByRole("button", { name: /^Mark as seen/ })).toBeVisible()
  expect(navigation()).toHaveTextContent("Alerts6")
})

it("marks all as seen", async () => {
  open()
  await stock("EEE")
  await user.click(screen.getByRole("button", { name: "Mark all as seen" }))
  await waitFor(() => {
    expect(navigation()).toHaveTextContent(/^Alerts$/)
  })
  expect(screen.queryByRole("button", { name: /^Mark as seen/ })).toBeNull()
  expect(screen.queryByRole("button", { name: "Mark all as seen" })).toBeNull()
  expect(stocks()).toEqual(["EEE", "AAA", "CCC", "DDD"])
})

it("restores all marks when marking all fails", async () => {
  open("/alerts", { "PUT /api/alerts/seen": httpError(500, "Locked.") })
  await stock("EEE")
  await user.click(screen.getByRole("button", { name: "Mark all as seen" }))
  expect(await screen.findByRole("alert")).toHaveTextContent("Locked.")
  expect(screen.getAllByRole("button", { name: /^Mark as seen/ })).toHaveLength(
    6
  )
  // The one that was seen before still is.
  expect(
    screen.getAllByRole("button", { name: /^Mark as not seen/ })
  ).toHaveLength(1)
})

it("filters by level, in the URL", async () => {
  open()
  await stock("EEE")
  await user.click(screen.getByRole("radio", { name: "Serious" }))
  expect(stocks()).toEqual(["EEE", "AAA", "CCC"])
  expect(screen.queryByRole("region", { name: "The whole market" })).toBeNull()
  expect(shown()).not.toContain("New warning sign")
  await waitFor(() => {
    expect(address()).toBe("/alerts?level=serious")
  })
})

it("hides the seen ones, in the URL, but not one that is marked now", async () => {
  open()
  await stock("CCC")
  await user.click(screen.getByRole("switch", { name: "Also seen ones" }))
  expect(shown()).not.toContain("Uptrend lost")
  await waitFor(() => {
    expect(address()).toBe("/alerts?seen=no")
  })
  const own = await stock("EEE")
  await user.click(own.getByRole("button", { name: /^Mark as seen/ }))
  expect(
    await own.findByRole("button", { name: /^Mark as not seen/ })
  ).toBeVisible()
})

it("opens at the filters of the URL", async () => {
  open("/alerts?stock=AAA&level=warning&seen=no")
  await stock("AAA")
  expect(stocks()).toEqual(["AAA"])
  expect(shown()).toEqual(["New warning sign"])
  expect(screen.getByRole("switch")).not.toBeChecked()
})

it("says when no alert matches, and shows all again", async () => {
  open("/alerts?stock=QQQQ")
  expect(await screen.findByText(/No current alert matches/)).toBeVisible()
  await user.click(screen.getByRole("button", { name: "Show all" }))
  expect(stocks()).toHaveLength(4)
})

it("explains the rules by level when asked", async () => {
  open()
  const summary = await screen.findByText("How alerts work")
  expect(summary.closest("details")).not.toHaveAttribute("open")
  await user.click(summary)
  const table = within(screen.getByRole("table", { name: "How alerts work" }))
  expect(
    table.getAllByRole("rowgroup", { name: /./ }).map((part) =>
      within(part)
        .getAllByRole("row")
        .map((row) => row.textContent)
    )
  ).toEqual(
    [
      ["SeriousBroken by its own rule.", "Stop-loss reached"],
      ["WarningThe picture got worse.", "New warning sign"],
      ["NoticeSomething to know about.", "Rating fell sharply", "Weak market"],
      ["Plan eventThis is no bad news.", "Sell level reached"],
    ].map(([level, ...names]) => [
      level,
      ...names.map(
        (name) =>
          `${name}The rule of ${name}.How long ${name} counts.Keep watching: look at ${name}.`
      ),
    ])
  )
})

it("always shows the notes", async () => {
  open()
  expect(await screen.findByText("Decision support, not advice.")).toBeVisible()
  await user.click(screen.getByRole("radio", { name: "Log" }))
  expect(
    await screen.findByText("Alerts of the same days go together.")
  ).toBeVisible()
  expect(screen.getByText("Decision support, not advice.")).toBeVisible()
})

const cells = (row: HTMLElement) =>
  within(row)
    .getAllByRole("cell")
    .map((cell) => cell.textContent)

it("shows the log with what the price did", async () => {
  open()
  await stock("AAA")
  await user.click(screen.getByRole("radio", { name: "Log" }))
  expect(address()).toBe("/alerts?view=log")
  const table = await screen.findByRole("table", { name: "Logged alerts" })
  const [, sign, stop, fall] = within(table).getAllByRole("row")
  expect(cells(sign as HTMLElement).slice(4)).toEqual([
    "9 Dec 2026",
    "current",
    "not yet",
    "not yet",
  ])
  expect(cells(stop as HTMLElement).slice(6)).toEqual(["-3.10%", "not yet"])
  expect(cells(fall as HTMLElement)).toEqual([
    "8 Dec 2026",
    "BBBBeta Bank",
    "Serious",
    "Large fall on high volumeThe stop-loss of 95.00 was reached.",
    "9 Dec 2026",
    "Over: its basis no longer holds.",
    "+2.00%",
    "+5.00%",
  ])
})

it("marks figures from too few alerts", async () => {
  open("/alerts?view=log")
  const table = await screen.findByRole("table", {
    name: "What the price did afterwards",
  })
  const [, , fall, stop] = within(table).getAllByRole("row")
  expect(cells(fall as HTMLElement)).toEqual(
    // The number of alerts, then each number of sessions with its mark.
    [
      "40",
      ...["35", "+1.10%", "+0.40%", "40.0%", ""],
      ...["3", "-10.00%", "-20.00%", "100.0%", "too few"],
    ]
  )
  expect(cells(stop as HTMLElement).slice(6)).toEqual([
    ...["0", "–", "–", "–", ""],
  ])
  expect(
    screen.getByText("Fewer than 30 alerts: too few to judge by.")
  ).toBeVisible()
})

it("filters the log by stock", async () => {
  open("/alerts?view=log&stock=BBB")
  const table = await screen.findByRole("table", { name: "Logged alerts" })
  expect(within(table).getAllByRole("row")).toHaveLength(2)
  await user.click(screen.getByRole("combobox", { name: "Stock" }))
  await user.click(await screen.findByRole("option", { name: "AAA" }))
  expect(within(table).getAllByRole("row")).toHaveLength(3)
  await waitFor(() => {
    expect(address()).toBe("/alerts?view=log&stock=AAA")
  })
})

it("says that nothing is logged", async () => {
  open("/alerts?view=log", {
    "GET /api/alerts/log": ok({ ...LOG, entries: [], empty_text: "None yet." }),
  })
  expect(await screen.findByText("None yet.")).toBeVisible()
  expect(screen.queryByRole("table")).toBeNull()
})

it("counts without a triangle when no serious one is unseen", async () => {
  const seen = SOME_ALERTS.filter(({ level }) => level === "notice")
  open("/backtest", {
    "GET /api/alerts/count": ok(fakeAlerts(seen).counts),
  })
  await waitFor(() => {
    expect(navigation()).toHaveTextContent(/^Alerts2 not marked as seen$/)
  })
  expect(within(navigation()).queryByTestId("warning-mark")).toBeNull()
})
