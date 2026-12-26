import { cleanup, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { useLocation } from "react-router"
import { expect, it } from "vitest"

import { fakeAlerts, SOME_ALERTS } from "@/test/fakeAlerts"
import { META, fakeApi, httpError, ok, renderApp } from "@/test/fakeApi"
import { stockEndpoints } from "@/test/fakeExplanations"
import {
  EMPTY_PORTFOLIO,
  fakeDetails,
  HELD,
  ONE_HELD,
  PURCHASE,
  SALE,
  SNAPSHOT,
  SOLD,
  UNPRICED,
} from "@/test/fakePortfolio"
import { STOCKS } from "@/test/fakeStocks"

const GET = "GET /api/portfolio/positions/11"
const user = userEvent.setup()

function Address() {
  return <output data-testid="address">{useLocation().pathname}</output>
}
const address = () => screen.getByTestId("address").textContent

function open(path: string, endpoints: Parameters<typeof fakeApi>[0] = {}) {
  const fetchMock = fakeApi({
    "GET /api/scan/latest": ok(STOCKS),
    ...stockEndpoints(STOCKS.rows),
    "GET /api/portfolio": ok(ONE_HELD),
    [GET]: ok(fakeDetails(HELD, [PURCHASE, SALE])),
    "GET /api/portfolio/positions/21": ok(fakeDetails(UNPRICED)),
    "GET /api/portfolio/positions/31": ok(fakeDetails(SOLD)),
    ...endpoints,
  })
  renderApp(path, <Address />)
  return fetchMock
}

const comparison = async (name: RegExp) => {
  const table = await screen.findByRole("table", {
    name: "At the purchase and now",
  })
  const header = within(table).getByRole("rowheader", { name })
  return within(header.closest("tr") as HTMLElement)
    .getAllByRole("cell")
    .map((cell) => cell.textContent)
}

it("shows the figures of the table and links to the stock", async () => {
  open("/portfolio/11")
  const figures = within(await screen.findByLabelText("Figures"))
  expect(figures.getByText("Unrealised").nextElementSibling).toHaveTextContent(
    "-125.00-10.00%"
  )
  expect(
    screen.getByRole("button", { name: "Sell: record a sale of AAA" })
  ).toBeVisible()
  expect(
    await screen.findByRole("link", { name: "Open in the Scanner" })
  ).toHaveAttribute("href", expect.stringContaining("stock=AAA"))
  expect(screen.getByText("The app only records.")).toBeVisible()
})

it("lists the transactions, with today's shares only where a split changed them", async () => {
  const changed = {
    ...PURCHASE,
    split_adjusted_shares: 125,
    split_adjusted_price: 10,
  }
  open("/portfolio/11", { [GET]: ok(fakeDetails(HELD, [changed, SALE])) })
  const table = await screen.findByRole("table", { name: "Transactions" })
  const [, purchase, sale] = within(table)
    .getAllByRole("row")
    .map((line) => line.textContent)
  expect(purchase).toMatch(/1 Dec 2026purchase12\.5100\.001\.501,251\.50125 at/)
  expect(purchase).toContain("first try")
  expect(sale).toMatch(/10 Dec 2026sale297\.001\.50192\.50-7\.5010\.5100\.12/)
})

it("edits a transaction with the same form", async () => {
  let sent: unknown
  open("/portfolio/11", {
    "PUT /api/portfolio/transactions/11": async (request) => {
      sent = await request.json()
      return ok({ transaction: PURCHASE, snapshot: null })
    },
  })
  await user.click(
    await screen.findByRole("button", {
      name: "Edit the purchase of 2026-12-01",
    })
  )
  expect(await screen.findByRole("dialog")).toHaveAccessibleName(
    "Edit the purchase of AAA"
  )
  expect(screen.getByText(META.portfolio.edit_note)).toBeVisible()
  expect(screen.queryByText("Strategy this purchase follows")).toBeNull()
  expect(screen.getByLabelText("Date")).toHaveValue("2026-12-01")
  expect(screen.getByLabelText("Fees, USD")).toHaveValue("1.5")
  await user.clear(screen.getByLabelText("Price per share, USD"))
  await user.type(screen.getByLabelText("Price per share, USD"), "99,5")
  await user.click(screen.getByRole("button", { name: "Save changes" }))
  expect(
    await screen.findByText("The purchase of AAA is changed.")
  ).toBeVisible()
  expect(sent).toEqual({
    date: "2026-12-01",
    price: "99.5",
    shares: "12.5",
    fees: "1.5",
    note: "first try",
  })
})

it("asks before it deletes, and shows why it cannot", async () => {
  const fetchMock = open("/portfolio/11", {
    "DELETE /api/portfolio/transactions/11": httpError(
      409,
      "More shares would be sold than were held."
    ),
  })
  const deletions = () =>
    fetchMock.mock.calls.filter(([{ method }]) => method === "DELETE").length
  await user.click(
    await screen.findByRole("button", {
      name: "Delete the purchase of 2026-12-01",
    })
  )
  const dialog = within(await screen.findByRole("alertdialog"))
  expect(
    dialog.getByText("AAA, purchase of 1 Dec 2026: 12.5 shares at 100.00 USD")
  ).toBeVisible()
  expect(dialog.getByText(META.portfolio.delete_note)).toBeVisible()
  expect(dialog.getByRole("button", { name: "Cancel" })).toHaveFocus()
  expect(deletions()).toBe(0)
  await user.click(dialog.getByRole("button", { name: "Delete" }))
  expect(await dialog.findByRole("alert")).toHaveTextContent(
    "More shares would be sold than were held."
  )
  expect(deletions()).toBe(1)
})

it("goes to all positions when the last transaction is deleted", async () => {
  let isDeleted = false
  open("/portfolio/11", {
    [GET]: () =>
      isDeleted
        ? httpError(404, "There is no position 11.")
        : ok(fakeDetails(HELD)),
    "GET /api/portfolio": () => ok(isDeleted ? EMPTY_PORTFOLIO : ONE_HELD),
    "DELETE /api/portfolio/transactions/11": () => {
      isDeleted = true
      return { status: 204, body: null }
    },
  })
  await user.click(await screen.findByRole("button", { name: /^Delete/ }))
  await user.click(await screen.findByRole("button", { name: "Delete" }))
  expect(await screen.findByText("Nothing is recorded yet")).toBeVisible()
  expect(address()).toBe("/portfolio")
  expect(screen.getByText("The purchase of AAA is deleted.")).toBeVisible()
})

it("follows a position whose first purchase has changed", async () => {
  const moved = { ...HELD, id: 7 }
  open("/portfolio/11", {
    "GET /api/portfolio": ok({ ...ONE_HELD, open_positions: [moved] }),
    [GET]: httpError(404, "There is no position 11."),
    "GET /api/portfolio/positions/7": ok(fakeDetails(moved)),
  })
  expect(
    await screen.findByRole("table", { name: "Transactions" })
  ).toBeVisible()
  expect(address()).toBe("/portfolio/7")
})

it("says when there is no such position", async () => {
  open("/portfolio/99", {
    "GET /api/portfolio/positions/99": httpError(
      404,
      "There is no position 99."
    ),
  })
  expect(await screen.findByText("There is no position 99.")).toBeVisible()
  expect(screen.getByRole("link", { name: "All positions" })).toHaveAttribute(
    "href",
    "/portfolio"
  )
})

it("does not ask for a position that is no number", async () => {
  open("/portfolio/abc")
  expect(
    await screen.findByText("This address names no position.")
  ).toBeVisible()
})

it("applies a split when it is switched on, and shows a refusal", async () => {
  let sent: unknown
  open("/portfolio/21", {
    "PUT /api/portfolio/splits/ZZZ/2026-06-29": async (request) => {
      sent = await request.json()
      return httpError(409, "The sale would not fit any more.")
    },
  })
  const splits = within(
    await screen.findByRole("list", { name: "Splits of ZZZ" })
  )
  expect(splits.getByText("WAITS FOR YOU")).toBeVisible()
  expect(splits.getByText("This can be a spin-off.")).toBeVisible()
  await user.click(splits.getByRole("switch"))
  expect(await splits.findByRole("alert")).toHaveTextContent(
    "The sale would not fit any more."
  )
  expect(sent).toEqual({ applied: true })
  expect(splits.getByRole("switch")).not.toBeChecked()
})

it("puts the purchase beside the newest scan", async () => {
  open("/portfolio/11")
  expect(await comparison(/Scan of/)).toEqual(["1 Dec 2026", "21 Dec 2026"])
  const [then, now] = await comparison(/Short-term/)
  expect(then).toContain("base 70")
  expect(then).toContain("+5, final 75")
  expect(now).toContain("base 70, no written text")
  expect(await comparison(/Invalidation/)).toEqual([
    "91.50 (Swing low)",
    expect.any(String),
  ])
  const [outlook] = await comparison(/Outlook/)
  expect(outlook).toContain("55% chance of a higher close")
  expect(outlook).toContain(META.explanation.sample_flag.id)
  expect(outlook).toContain("As of 1 Dec 2026")
  expect((await comparison(/Market conditions/))[0]).toBe("48, Calm market")
  expect((await comparison(/quality/))[0]).toBe("61")
})

it("says what became of the plan and of the level", async () => {
  open("/portfolio/11")
  const since = within(
    await screen.findByRole("region", { name: "Since the purchase" })
  )
  expect(
    since.getByText("The stop-loss was reached on 2026-12-08.")
  ).toBeVisible()
  expect(since.getByText(/The first close below 91\.50 was/)).toBeVisible()
})

it("compares with the index, or says why it cannot", async () => {
  open("/portfolio/11")
  const index = within(
    await screen.findByLabelText("The same money in SPY", { selector: "dl" })
  )
  expect(index.getByText("Paid in").nextElementSibling).toHaveTextContent(
    "1,250.00"
  )
  expect(index.getByText("Result").nextElementSibling).toHaveTextContent(
    "+25.00+2.00%"
  )
})

it("says what is not known about an unrated stock recorded later", async () => {
  open("/portfolio/21")
  expect(await screen.findByText("Recorded after the fact.")).toBeVisible()
  expect(await comparison(/Scan of/)).toEqual([
    "1 Dec 2026Not a stock of that scan.",
    "21 Dec 2026Not rated in the newest scan.",
  ])
  expect(await comparison(/Outlook/)).toEqual(["–", "–"])
  expect(
    screen.getByText("No price of the index on the day of the purchase.")
  ).toBeVisible()
  // It is in no list, so its check is what there is.
  expect(screen.getByRole("link", { name: "Open the check" })).toHaveAttribute(
    "href",
    "/check/ZZZ"
  )
})

it("shows a closed position without a sale and without today", async () => {
  open("/portfolio/31")
  expect(await comparison(/Scan of/)).toEqual(["1 Dec 2026"])
  expect(screen.queryByRole("button", { name: /^Sell/ })).toBeNull()
  expect(
    screen.getByText(
      "The position is closed, so it is not compared with today."
    )
  ).toBeVisible()
})

it("shows the newest purchase first and folds the others", async () => {
  const [first] = HELD.purchases
  if (!first) throw new Error("no purchase")
  const second = {
    ...first,
    transaction_id: 12,
    date: "2026-12-11",
    snapshot: { ...SNAPSHOT, scan_date: "2026-12-11" },
  }
  open("/portfolio/11", {
    [GET]: ok(fakeDetails({ ...HELD, purchases: [first, second] })),
  })
  await waitFor(() => {
    const parts = screen.getAllByText(/^Purchase of/)
    expect(parts.map((part) => part.textContent)).toEqual([
      "Purchase of 11 Dec 2026",
      "Purchase of 1 Dec 2026",
    ])
    expect(parts.map((part) => part.closest("details")?.open)).toEqual([
      true,
      false,
    ])
  })
})

it("lists the current alerts of the position, which can be marked", async () => {
  let alerts = SOME_ALERTS
  open("/portfolio/11", {
    "GET /api/alerts": () => ok(fakeAlerts(alerts)),
    "GET /api/alerts/count": () => ok(fakeAlerts(alerts).counts),
    "PUT /api/alerts/1/seen": () => {
      alerts = alerts.map((alert) =>
        alert.id === 1 ? { ...alert, seen_at: "2026-12-21T10:00:00Z" } : alert
      )
      return ok(fakeAlerts(alerts).counts)
    },
  })
  const section = within(await screen.findByRole("region", { name: "Alerts" }))
  const list = within(
    await section.findByRole("list", { name: "Alerts of AAA" })
  )
  expect(list.getAllByRole("listitem")).toHaveLength(2)
  expect(section.getByText(/Recorded after the fact/)).toBeVisible()
  // What holds for every stock holds for this one too.
  expect(section.getByText(/^Not checked: Negative news\./)).toBeVisible()
  expect(section.getByText("Decision support, not advice.")).toBeVisible()
  expect(
    section.getByRole("link", { name: "All logged alerts of AAA" })
  ).toHaveAttribute("href", "/alerts?view=log&stock=AAA")
  await user.click(list.getByRole("button", { name: /Stop-loss reached/ }))
  expect(
    await list.findByRole("button", { name: /^Mark as not seen: Stop-loss/ })
  ).toBeVisible()
})

it("says that a position has no alert, and nothing about a closed one", async () => {
  open("/portfolio/11")
  expect(
    await screen.findByText("This stock has no current alert.")
  ).toBeVisible()
  cleanup()
  open("/portfolio/31")
  await screen.findByLabelText("Figures")
  expect(screen.queryByRole("region", { name: "Alerts" })).toBeNull()
})
