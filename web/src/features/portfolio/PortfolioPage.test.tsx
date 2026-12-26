import { screen, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { useLocation } from "react-router"
import { expect, it } from "vitest"

import { EXIT, SELL_LEVEL, shortAlert, SIGN, STOP } from "@/test/fakeAlerts"
import { type Answer, fakeApi, httpError, ok, renderApp } from "@/test/fakeApi"
import { HELD, PORTFOLIO, PREFILL, UNPRICED } from "@/test/fakePortfolio"

const LIST = "GET /api/portfolio"
const user = userEvent.setup()

function Address() {
  return <output data-testid="address">{useLocation().pathname}</output>
}

function open(endpoints: Parameters<typeof fakeApi>[0] = {}) {
  const fetchMock = fakeApi({ [LIST]: ok(PORTFOLIO), ...endpoints })
  renderApp("/portfolio", <Address />)
  return fetchMock
}

const row = async (table: string, ticker: string) => {
  const found = await screen.findByRole("table", { name: table })
  const link = within(found).getByRole("link", { name: ticker })
  return link.closest("tr") as HTMLElement
}

it("says what an empty portfolio is for", async () => {
  fakeApi()
  renderApp("/portfolio")
  expect(await screen.findByText("Nothing is recorded yet")).toBeVisible()
  expect(
    within(screen.getByRole("main")).getByRole("link", { name: "Scanner" })
  ).toHaveAttribute("href", "/scanner")
  expect(screen.getByText("The app only records.")).toBeVisible()
  expect(screen.queryByRole("table")).toBeNull()
})

it("says that it is loading", async () => {
  open({ [LIST]: () => new Promise<Answer>(() => undefined) })
  expect(await screen.findByText("Loading the portfolio")).toBeVisible()
})

it("says why it could not be loaded", async () => {
  open({ [LIST]: httpError(500, "The file is locked.") })
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "The portfolio could not be loaded" + "The file is locked."
  )
})

it("shows the totals as the API has them, with what they leave out", async () => {
  open()
  const totals = within(await screen.findByRole("region", { name: "Totals" }))
  const value = (name: string) =>
    totals.getByText(name).nextElementSibling?.textContent
  expect(value("Invested")).toBe("1,250.25")
  expect(value("Current value")).toBe("1,125.75")
  expect(value("Unrealised result")).toBe("-124.50-9.96%")
  expect(value("Realised result")).toBe("+90.00")
  expect(value("Result of the same money in SPY")).toBe("+50.00+3.00%")
  expect(value("Your result against SPY")).toBe("-84.50")
  expect(totals.getByText("The value leaves out ZZZ: no price.")).toBeVisible()
})

it("shows an open position with its rating, level and plan", async () => {
  open()
  const cells = within(await row("Open positions", "AAA"))
    .getAllByRole("cell")
    .map((cell) => cell.textContent)
  expect(cells.slice(0, 9)).toEqual([
    "AAAAlpha Works",
    "12.5",
    "1,250.00100.00",
    "90.0021 Dec 2026",
    "1,125.00",
    "-125.00-10.00%",
    "–",
    "20",
    "+2.00%-150.00",
  ])
  expect(cells[10]).toBe("91.50closed below on 10 Dec 2026")
  expect(cells[11]).toBe("Short-term planstop-loss reached on 8 Dec 2026")
  const rating = within(await row("Open positions", "AAA"))
  expect(
    rating.getByRole("img", { name: "Short-term at the purchase: 75 of 100" })
  ).toBeVisible()
  expect(
    rating.getByRole("img", { name: "Short-term now: 33 of 100" })
  ).toBeVisible()
})

it("shows a position without a price, and says why", async () => {
  open()
  const cells = within(await row("Open positions", "ZZZ")).getAllByRole("cell")
  expect(cells[0]).toHaveTextContent(/^ZZZ$/)
  expect(cells[3]).toHaveTextContent(/^–$/)
  expect(cells[6]).toHaveTextContent("+30.00+30.00%")
  const notices = within(screen.getByRole("list", { name: "To check" }))
  expect(
    notices.getByText(/No price of ZZZ is cached\. 1 split of ZZZ/)
  ).toBeVisible()
  expect(
    notices.getByRole("link", { name: "Open the position in ZZZ" })
  ).toHaveAttribute("href", "/portfolio/21")
  // Said once, although the totals list it as well.
  expect(notices.getAllByText(/1 split of ZZZ/)).toHaveLength(1)
  expect(notices.getByText("1 split of QQQQ was not applied.")).toBeVisible()
})

it("shows a closed position, which cannot be sold", async () => {
  open()
  const closed = await row("Closed positions", "BBB")
  expect(
    within(closed)
      .getAllByRole("cell")
      .map((cell) => cell.textContent)
  ).toEqual([
    "BBBBeta Bank",
    "1 Dec 2026",
    "15 Dec 2026",
    "14",
    "400.00",
    "460.00",
    "+60.00+15.00%",
    "+2.00%-150.00",
  ])
  expect(within(closed).queryByRole("button", { name: /Sell/ })).toBeNull()
})

it("shows records that do not add up, with what can correct them", async () => {
  open()
  const broken = within(
    await screen.findByRole("region", { name: "Records of QQQQ to correct" })
  )
  expect(broken.getByText(/more shares of QQQQ would be sold/)).toBeVisible()
  expect(broken.getAllByRole("button", { name: /^Edit/ })).toHaveLength(2)
  expect(broken.getAllByRole("button", { name: /^Delete/ })).toHaveLength(2)
  expect(broken.getByRole("switch")).not.toBeChecked()
})

it("says nothing about the newest purchase when there is one of each", async () => {
  open()
  await screen.findByRole("table", { name: "Open positions" })
  expect(screen.queryByText(/those of the newest purchase/)).toBeNull()
})

it("marks a stock that was bought several times", async () => {
  const purchases = [...UNPRICED.purchases, ...UNPRICED.purchases]
  open({
    [LIST]: ok({ ...PORTFOLIO, open_positions: [{ ...UNPRICED, purchases }] }),
  })
  expect(await screen.findByText("2 purchases")).toBeVisible()
  expect(screen.getByText(/those of the newest purchase/)).toBeVisible()
})

it("has the notes and the files", async () => {
  open()
  expect(
    await screen.findByRole("link", { name: "Transactions (CSV)" })
  ).toHaveAttribute("href", "/api/portfolio/export/transactions.csv")
  expect(screen.getByRole("link", { name: "Positions (CSV)" })).toHaveAttribute(
    "href",
    "/api/portfolio/export/positions.csv"
  )
  expect(screen.getByText("Dividends are not counted.")).toBeVisible()
})

it("opens a position with a click on its row, but not with 'Sell'", async () => {
  open({
    "GET /api/portfolio/prefill/AAA": ok(PREFILL),
    "GET /api/portfolio/positions/11": httpError(500, "Stop here."),
  })
  const position = await row("Open positions", "AAA")
  await user.click(within(position).getByRole("button", { name: /^Sell/ }))
  expect(await screen.findByRole("dialog")).toHaveAccessibleName(
    "Record a sale of AAA"
  )
  expect(screen.getByTestId("address")).toHaveTextContent(/^\/portfolio$/)
  await user.keyboard("{Escape}")
  await user.click(within(position).getByText("1,125.00"))
  expect(screen.getByTestId("address")).toHaveTextContent("/portfolio/11")
})

it("marks the current alerts of a position and leads to them", async () => {
  const withAlerts = (alerts: typeof HELD.alerts) =>
    ok({ ...PORTFOLIO, open_positions: [{ ...HELD, alerts }] })
  open({ [LIST]: withAlerts([STOP, SIGN].map(shortAlert)) })
  const mark = within(await row("Open positions", "AAA")).getByRole("link", {
    name: /alerts/,
  })
  expect(mark).toHaveTextContent("Serious2 alertsNot marked as seen")
  expect(mark).toHaveAttribute("href", "/alerts?stock=AAA")
  expect(within(mark).getByTestId("warning-mark")).toBeVisible()
})

it("marks seen alerts quietly, and a plan event without a warning", async () => {
  open({
    [LIST]: ok({
      ...PORTFOLIO,
      open_positions: [
        { ...HELD, alerts: [shortAlert(EXIT)] },
        { ...UNPRICED, alerts: [shortAlert(SELL_LEVEL)] },
      ],
    }),
  })
  const seen = within(await row("Open positions", "AAA"))
  expect(seen.getByRole("link", { name: /1 alert$/ })).toBeVisible()
  const plan = within(await row("Open positions", "ZZZ"))
  expect(plan.getByRole("link", { name: /Plan event/ })).toBeVisible()
  expect(plan.queryByTestId("warning-mark")).toBeNull()
})
