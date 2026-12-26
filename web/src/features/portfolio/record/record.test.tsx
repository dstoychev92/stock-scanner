/** Recording purchases and sales from every place that has a button for it, and the held mark. */

import { cleanup, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { useLocation } from "react-router"
import { beforeEach, expect, it, vi } from "vitest"

import { EXIT, shortAlert, SIGN, STOP } from "@/test/fakeAlerts"
import {
  type Answer,
  fakeApi,
  httpError,
  META,
  ok,
  renderApp,
} from "@/test/fakeApi"
import { CHECK, stored } from "@/test/fakeChecks"
import { stockEndpoints } from "@/test/fakeExplanations"
import {
  EMPTY_PORTFOLIO,
  HELD,
  ONE_HELD,
  PORTFOLIO,
  PREFILL,
  PURCHASE,
  SALE,
} from "@/test/fakePortfolio"
import { STOCKS } from "@/test/fakeStocks"

// The chart has its own tests.
vi.mock("@/features/scanner/chart/PriceChart", () => ({
  PriceChart: () => <p>the chart</p>,
}))

const LIST = "GET /api/portfolio"
const PREFILLED = "GET /api/portfolio/prefill/AAA"
const POST = "POST /api/portfolio/transactions"

const user = userEvent.setup()

beforeEach(() => {
  vi.spyOn(Element.prototype, "clientHeight", "get").mockReturnValue(800)
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query.includes("min-width"),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }))
})

function Address() {
  const { pathname, search } = useLocation()
  return <output data-testid="address">{pathname + search}</output>
}
const address = () => screen.getByTestId("address").textContent

type Endpoints = NonNullable<Parameters<typeof fakeApi>[0]>

/** Opens a page of an app whose API notes what is posted. */
function open(path: string, endpoints: Endpoints = {}) {
  const posted: unknown[] = []
  const fetchMock = fakeApi({
    "GET /api/scan/latest": ok(STOCKS),
    ...stockEndpoints(STOCKS.rows),
    [PREFILLED]: ok(PREFILL),
    [POST]: async (request) => {
      posted.push(await request.json())
      return ok({ transaction: PURCHASE, snapshot: null })
    },
    ...endpoints,
  })
  renderApp(path, <Address />)
  const asked = (name: string) =>
    fetchMock.mock.calls.filter(
      ([{ method, url }]) => `${method} ${new URL(url).pathname}` === name
    ).length
  return { posted, asked }
}

const BUY = "Buy: record a purchase of AAA"
const SELL = "Sell: record a sale of AAA"
const dialog = () => screen.findByRole("dialog")
const field = (name: string) => screen.getByLabelText<HTMLInputElement>(name)
const press = (name: string) =>
  user.click(within(screen.getByRole("dialog")).getByRole("button", { name }))

async function type(name: string, text: string) {
  await user.clear(field(name))
  await user.type(field(name), text)
}

it("opens the form from a row, filled in, without selecting the row", async () => {
  open("/scanner")
  await user.click(await screen.findByRole("button", { name: BUY }))
  expect(await dialog()).toHaveAccessibleName("Record a purchase of AAA")
  expect(await screen.findByLabelText("Date")).toHaveValue("2026-12-21")
  expect(field("Price per share, USD")).toHaveValue("1250.5")
  expect(field("Price per share, USD")).toHaveFocus()
  expect(field("Price per share, USD")).toHaveAccessibleDescription(
    /the close of 18 Dec 2026, the newest cached one/
  )
  expect(field("Number of shares")).toHaveValue("")
  expect(field("Fees, USD")).toHaveValue("0")
  expect(screen.getByText(META.portfolio.record_note)).toBeVisible()
  expect(
    screen.getByText(/Fits best in the newest scan: Short-term\./)
  ).toHaveTextContent(META.portfolio.strategy_note)
  expect(address()).toBe("/scanner")
})

it("opens the form from the details of a stock and closes it with Escape", async () => {
  open("/scanner?stock=AAA")
  const details = await screen.findByRole("complementary")
  const button = await within(details).findByRole("button", { name: BUY })
  await user.click(button)
  await dialog()
  await user.keyboard("{Escape}")
  await waitFor(() => {
    expect(screen.queryByRole("dialog")).toBeNull()
  })
  expect(button).toHaveFocus()
  // Escape closed the form, not the details behind it.
  expect(address()).toBe("/scanner?stock=AAA")
})

it("opens the form from the page of a check", async () => {
  open("/check/AAA", { "GET /api/stocks/AAA/check": ok(stored(CHECK)) })
  await user.click(await screen.findByRole("button", { name: BUY }))
  expect(await dialog()).toHaveAccessibleName("Record a purchase of AAA")
})

it("records a purchase and refreshes every view of the portfolio", async () => {
  let portfolio = EMPTY_PORTFOLIO
  const { posted } = open("/scanner", {
    [LIST]: () => ok(portfolio),
    [POST]: async (request) => {
      posted.push(await request.json())
      portfolio = ONE_HELD
      return ok({ transaction: PURCHASE, snapshot: null })
    },
  })
  await user.click(await screen.findByRole("button", { name: BUY }))
  await dialog()
  await screen.findByLabelText("Date")
  await type("Price per share, USD", "1240,25")
  expect(field("Price per share, USD")).toHaveAccessibleDescription(
    /read as a decimal point: 1240\.25/
  )
  await type("Number of shares", "3")
  await type("Note", "first try")
  await user.click(screen.getByRole("radio", { name: "Medium-term" }))
  await press("Record purchase")

  const notice = await screen.findByRole("status", { name: "Recorded" })
  await waitFor(() => {
    expect(notice).toHaveTextContent("The purchase of AAA is recorded.")
  })
  expect(posted).toEqual([
    {
      ticker: "AAA",
      kind: "buy",
      date: "2026-12-21",
      price: "1240.25",
      shares: "3",
      fees: "0",
      note: "first try",
      strategy: "medium_term",
    },
  ])
  expect(screen.queryByRole("dialog")).toBeNull()
  expect(
    await within(notice).findByRole("link", { name: "Open the position" })
  ).toHaveAttribute("href", "/portfolio/11")
  expect(
    await screen.findByRole("link", { name: /Held since 1 Dec 2026/ })
  ).toBeVisible()
  // Nothing private in what other people could see.
  expect(address()).toBe("/scanner")
  expect(document.title).not.toMatch(/\d/)
  expect(notice).not.toHaveTextContent(/1240|3/)
})

it("sends an amount instead of shares, and no strategy", async () => {
  const { posted } = open("/scanner")
  await user.click(await screen.findByRole("button", { name: BUY }))
  await screen.findByLabelText("Date")
  await user.click(screen.getByRole("radio", { name: "Amount in USD" }))
  await user.type(
    screen.getByRole("textbox", { name: "Amount in USD" }),
    "1500"
  )
  await user.click(screen.getByRole("radio", { name: "None" }))
  expect(screen.queryByText(META.portfolio.strategy_note)).toBeNull()
  await press("Record purchase")
  await waitFor(() => {
    expect(posted).toHaveLength(1)
  })
  expect(posted[0]).toMatchObject({ amount: "1500", strategy: null })
  expect(posted[0]).not.toHaveProperty("shares")
})

it("points out what is missing or unclear and sends nothing", async () => {
  const { posted } = open("/scanner")
  await user.click(await screen.findByRole("button", { name: BUY }))
  await screen.findByLabelText("Date")
  await press("Record purchase")
  expect(field("Number of shares")).toHaveAccessibleDescription(
    "Type a number."
  )
  expect(field("Number of shares")).toHaveFocus()
  await user.type(field("Number of shares"), "1,000.5")
  expect(field("Number of shares")).toHaveAccessibleDescription(
    /without separators for thousands/
  )
  await press("Record purchase")
  expect(posted).toEqual([])
})

it("shows why a purchase is refused and keeps what was typed", async () => {
  open("/scanner", {
    [POST]: httpError(400, "The date lies in the future."),
  })
  await user.click(await screen.findByRole("button", { name: BUY }))
  await screen.findByLabelText("Date")
  await user.type(field("Number of shares"), "3")
  await press("Record purchase")
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "The date lies in the future."
  )
  expect(field("Number of shares")).toHaveValue("3")
})

it("cannot be sent twice or lost while it is being saved", async () => {
  const { asked } = open("/scanner", {
    [POST]: () => new Promise<Answer>(() => undefined),
  })
  await user.click(await screen.findByRole("button", { name: BUY }))
  await screen.findByLabelText("Date")
  await user.type(field("Number of shares"), "3{Enter}")
  expect(screen.getByRole("button", { name: "Record purchase" })).toBeDisabled()
  await user.type(field("Number of shares"), "{Enter}")
  expect(asked(POST)).toBe(1)
  await user.keyboard("{Escape}")
  await press("Cancel")
  expect(screen.getByRole("dialog")).toBeVisible()
})

it("says when nothing can be filled in", async () => {
  open("/scanner", { [PREFILLED]: httpError(404, "AAA is not known.") })
  await user.click(await screen.findByRole("button", { name: BUY }))
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "AAA is not known."
  )
})

it("marks a held stock and sells all of its shares from the details", async () => {
  const { posted } = open("/scanner?stock=AAA", {
    [LIST]: ok(ONE_HELD),
    [POST]: async (request) => {
      posted.push(await request.json())
      return ok({ transaction: SALE, snapshot: null })
    },
  })
  const details = await screen.findByRole("complementary")
  const button = await within(details).findByRole("button", { name: SELL })
  expect(
    await within(details).findByRole("link", { name: /Held since/ })
  ).toHaveAttribute("href", "/portfolio/11")
  await user.click(button)
  expect(await dialog()).toHaveAccessibleName("Record a sale of AAA")
  await screen.findByLabelText("Date")
  expect(field("Number of shares")).toHaveValue("12.5")
  expect(field("Number of shares")).toHaveAccessibleDescription(
    /You hold 12\.5/
  )
  expect(screen.queryByText("Strategy this purchase follows")).toBeNull()
  await press("Record sale")
  expect(await screen.findByText("The sale of AAA is recorded.")).toBeVisible()
  expect(posted[0]).toMatchObject({ kind: "sell", shares: "12.5" })
  expect(posted[0]).not.toHaveProperty("strategy")
})

it("marks only held stocks in the table, and the mark leads to the position", async () => {
  open("/scanner", {
    [LIST]: ok(PORTFOLIO),
    "GET /api/portfolio/positions/11": httpError(500, "Stop here."),
  })
  const mark = await screen.findByRole("link", { name: /Held since/ })
  // BBB was sold completely, and ZZZ is in no row.
  expect(screen.getAllByText("held")).toEqual([mark])
  await user.hover(mark)
  expect(await screen.findByRole("tooltip")).toHaveTextContent(
    "Held since 1 Dec 2026"
  )
  await user.click(mark)
  expect(address()).toBe("/portfolio/11")
})

it("counts the alerts again after a purchase", async () => {
  const { asked } = open("/scanner", { [LIST]: ok(EMPTY_PORTFOLIO) })
  await user.click(await screen.findByRole("button", { name: BUY }))
  await screen.findByLabelText("Date")
  await user.type(field("Number of shares"), "3")
  const before = asked("GET /api/alerts/count")
  await press("Record purchase")
  await waitFor(() => {
    expect(asked("GET /api/alerts/count")).toBe(before + 1)
  })
})

it("counts the alerts again after a decision about a split", async () => {
  const { asked } = open("/portfolio", {
    [LIST]: ok(PORTFOLIO),
    "PUT /api/portfolio/splits/QQQQ/2026-06-29": ok(
      PORTFOLIO.broken[0]?.splits[0]
    ),
  })
  const toggle = await screen.findByRole("switch")
  const before = asked("GET /api/alerts/count")
  await user.click(toggle)
  await waitFor(() => {
    expect(asked("GET /api/alerts/count")).toBe(before + 1)
  })
})

it("leads from the held mark to serious alerts that are not seen", async () => {
  const held = (alerts: typeof HELD.alerts) =>
    ok({ ...ONE_HELD, open_positions: [{ ...HELD, alerts }] })
  open("/scanner", { [LIST]: held([STOP, SIGN].map(shortAlert)) })
  expect(
    await screen.findByRole("link", { name: "AAA has alerts: open them" })
  ).toHaveAttribute("href", "/alerts?stock=AAA")
  cleanup()
  // The serious one is seen, the other one is only a warning.
  open("/scanner", { [LIST]: held([EXIT, SIGN].map(shortAlert)) })
  await screen.findByRole("link", { name: /Held since/ })
  expect(screen.queryByRole("link", { name: /has alerts/ })).toBeNull()
})
