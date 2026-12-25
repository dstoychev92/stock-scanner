import { act, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { useLocation, useNavigate } from "react-router"
import { beforeEach, describe, expect, it, vi } from "vitest"

import type { Check } from "@/api/types"
import {
  type Answer,
  fakeApi,
  httpError,
  META,
  ok,
  renderApp,
} from "@/test/fakeApi"
import { CACHED, CHECK, neverChecked, stored, UNRATED } from "@/test/fakeChecks"
import { PROFILE } from "@/test/fakeCompany"
import { SAMPLE, stockEndpoints } from "@/test/fakeExplanations"
import { STOCKS } from "@/test/fakeStocks"
import { ENTRY, fakeHistory, FROM_A_CHECK } from "@/test/fakeTrackRecord"

// The chart has its own tests.
vi.mock("@/features/scanner/chart/PriceChart", () => ({
  PriceChart: () => <p>the chart</p>,
}))

const GET = "GET /api/stocks/AAA/check"
const POST = "POST /api/stocks/AAA/check"
const HISTORY = "GET /api/stocks/AAA/history"

const user = userEvent.setup()

beforeEach(() => {
  vi.spyOn(Element.prototype, "clientHeight", "get").mockReturnValue(800)
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query.includes("min-width"),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }))
})

/** The address, and a way back. */
function Address() {
  const { pathname, search } = useLocation()
  const navigate = useNavigate()
  return (
    <>
      <output data-testid="address">{pathname + search}</output>
      <button onClick={() => void navigate(-1)}>go back</button>
      <button onClick={() => void navigate(1)}>go forward</button>
    </>
  )
}
const address = () => screen.getByTestId("address").textContent

type Endpoints = NonNullable<Parameters<typeof fakeApi>[0]>

function open(path: string, endpoints: Endpoints = {}) {
  const fetchMock = fakeApi({
    "GET /api/scan/latest": ok(STOCKS),
    ...stockEndpoints(STOCKS.rows),
    [GET]: ok(neverChecked("AAA")),
    [POST]: ok(CHECK),
    ...endpoints,
  })
  const view = renderApp(path, <Address />)
  /** The bodies of the requests that started a check. */
  const posted = async () =>
    Promise.all(
      fetchMock.mock.calls
        .map(([request]) => request)
        .filter(({ method }) => method === "POST")
        .map(async (request) => ({
          path: new URL(request.url).pathname,
          body: (await request.clone().json()) as unknown,
        }))
    )
  return { ...view, posted }
}

/** Opens the page of a stock with a stored check. */
async function show(check: Check, endpoints: Endpoints = {}) {
  const page = open("/check/AAA", { [GET]: ok(stored(check)), ...endpoints })
  await screen.findByText(check.origin_text, { exact: false })
  return page
}

const box = () => screen.getByRole("textbox", { name: "Ticker to check" })
const headerButton = () =>
  within(screen.getByRole("search")).getByRole("button", {
    name: "Check stock",
  })
const section = (name: string) => screen.getByRole("region", { name })

/** An endpoint that answers when it is told to. */
function held() {
  let answer: (answer: Answer) => void = () => undefined
  const promise = new Promise<Answer>((resolve) => {
    answer = resolve
  })
  return {
    endpoint: () => promise,
    answer: (value: Answer) =>
      act(async () => {
        answer(value)
        await promise
      }),
  }
}

describe("the search box in the header", () => {
  it.each(["/scanner", "/backtest", "/track-record", "/check/AAA"])(
    "is on %s",
    async (path) => {
      open(path)
      expect(await screen.findByRole("search")).toContainElement(box())
      expect(headerButton()).toBeEnabled()
    }
  )

  it("checks the typed stock on Enter", async () => {
    const { posted } = open("/track-record")
    await user.type(box(), " aaa {Enter}")
    expect(await screen.findByText(/This is a new check/)).toBeVisible()
    expect(address()).toBe("/check/AAA")
    expect(await posted()).toEqual([
      { path: "/api/stocks/AAA/check", body: { refresh: false } },
    ])
  })

  it("checks the typed stock with the button", async () => {
    const { posted } = open("/backtest")
    await user.type(box(), "aaa")
    await user.click(headerButton())
    expect(await screen.findByText(/This is a new check/)).toBeVisible()
    expect(await posted()).toHaveLength(1)
  })

  it("writes share classes with a dot", async () => {
    const { posted } = open("/backtest", {
      "GET /api/stocks/BRK.B/check": ok(neverChecked("BRK.B")),
      "POST /api/stocks/BRK.B/check": ok({ ...CHECK, ticker: "BRK.B" }),
    })
    await user.type(box(), "brk/b{Enter}")
    expect(await screen.findByText(/This is a new check/)).toBeVisible()
    expect(address()).toBe("/check/BRK.B")
    expect(await posted()).toHaveLength(1)
  })

  it("does nothing when it is empty", async () => {
    const { posted } = open("/backtest")
    await user.type(box(), "  {Enter}")
    await user.click(headerButton())
    expect(address()).toBe("/backtest")
    expect(await posted()).toEqual([])
  })
})

describe("only a click starts a check", () => {
  it("not opening the page, nor opening it again", async () => {
    const first = await show(CACHED)
    expect(await first.posted()).toEqual([])
    first.unmount()
    const again = await show(CACHED)
    expect(await again.posted()).toEqual([])
  })

  it("not going back and forward to a finished one", async () => {
    const { posted } = open("/backtest")
    await user.type(box(), "AAA{Enter}")
    await screen.findByText(/This is a new check/)
    await user.click(screen.getByRole("button", { name: "go back" }))
    await waitFor(() => {
      expect(address()).toBe("/backtest")
    })
    await user.click(screen.getByRole("button", { name: "go forward" }))
    expect(await screen.findByText(/This is a new check/)).toBeVisible()
    expect(await posted()).toHaveLength(1)
  })

  it("the button on the page of a stock that was never checked", async () => {
    const { posted } = open("/check/aaa")
    expect(await screen.findByText("AAA was not checked yet.")).toBeVisible()
    expect(await posted()).toEqual([])
    await user.click(screen.getByRole("button", { name: "Check now" }))
    expect(await screen.findByText(/This is a new check/)).toBeVisible()
    expect(await posted()).toHaveLength(1)
  })

  it("the button in the details panel of the Scanner", async () => {
    const { posted } = open("/scanner?stock=AAA")
    const details = await screen.findByRole("complementary")
    await user.click(
      await within(details).findByRole("button", { name: "Check stock" })
    )
    expect(await screen.findByText(/This is a new check/)).toBeVisible()
    expect(address()).toBe("/check/AAA")
    expect(await posted()).toEqual([
      { path: "/api/stocks/AAA/check", body: { refresh: false } },
    ])
  })
})

describe("while a check runs", () => {
  it("says so, keeps the older check and disables the buttons", async () => {
    const run = held()
    const { posted } = await show(CACHED, { [POST]: run.endpoint })
    await user.click(screen.getByRole("button", { name: "Refresh" }))
    expect(screen.getByRole("article")).toHaveAttribute("aria-busy", "true")
    expect(screen.getByText(/^Checking AAA:/)).toBeVisible()
    expect(section("What happened")).toBeVisible()
    expect(screen.getByRole("button", { name: "Refresh" })).toBeDisabled()
    expect(headerButton()).toBeDisabled()
    await user.type(box(), "BBB{Enter}")
    expect(address()).toBe("/check/AAA")

    await run.answer(ok(CHECK))
    expect(await screen.findByText(/This is a new check/)).toBeVisible()
    expect(screen.getByRole("article")).toHaveAttribute("aria-busy", "false")
    expect(headerButton()).toBeEnabled()
    expect(await posted()).toEqual([
      { path: "/api/stocks/AAA/check", body: { refresh: true } },
    ])
  })

  it("loads the history again when it is done", async () => {
    let entries = [ENTRY]
    await show(CACHED, { [HISTORY]: () => ok(fakeHistory("AAA", entries)) })
    await within(section("History")).findByText(/top stock/)
    entries = [
      { ...ENTRY, id: 2, group: "checked on demand", source: FROM_A_CHECK },
      ENTRY,
    ]
    await user.click(screen.getByRole("button", { name: "Refresh" }))
    const mark = await within(section("History")).findByRole("button", {
      name: "CHECK",
    })
    expect(mark).toBeVisible()
  })
})

describe("a written check", () => {
  it("says from when everything is", async () => {
    await show(CACHED)
    expect(
      screen.getByRole("heading", { name: /^Check of AAA\s*Alpha Works/ })
    ).toHaveTextContent("Alpha Works · Energy")
    const dates = screen.getByRole("list", { name: "Dates of the data" })
    expect(
      within(dates)
        .getAllByRole("listitem")
        .map((item) => item.textContent)
    ).toEqual([
      "Prices and signals: close of Mon, 21 Dec 2026, 1,234.50",
      "Market conditions: Fri, 18 Dec 2026",
      "Statistics of past cases: Thu, 17 Dec 2026",
      "The news was downloaded for this check.",
    ])
    expect(screen.getByText(/^Latest price/)).toHaveTextContent(
      /1,250\.00 from .* \(your time\), \+1\.26% since the close\. It can be delayed\./
    )
    expect(screen.getByRole("list", { name: "Notices" })).toHaveTextContent(
      "The earnings date could not be downloaded."
    )
    expect(
      screen.getByRole("link", { name: "Open in the Scanner" })
    ).toHaveAttribute("href", "/scanner?stock=AAA")
  })

  it("says what the company does, above the figures", async () => {
    await show(CACHED, { "GET /api/stocks/AAA/company": ok(PROFILE) })
    const company = section("Company")
    await within(company).findByText(PROFILE.summary ?? "")
    expect(company).toHaveTextContent("3.4 trillion USD")
    expect(
      company.compareDocumentPosition(section("What happened")) &
        Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy()
  })

  it("leads to an excluded stock in its list", async () => {
    await show(CACHED, {
      "GET /api/scan/latest": ok({
        ...STOCKS,
        rows: [],
        excluded: [{ ...STOCKS.excluded[0], ticker: "AAA" }],
      }),
    })
    expect(
      screen.getByRole("link", { name: "Open in the Scanner" })
    ).toHaveAttribute("href", "/scanner?view=excluded&stock=AAA")
  })

  it("shows no latest price if there is none", async () => {
    await show({ ...CACHED, latest_price: null, notices: [] })
    expect(screen.queryByText(/^Latest price/)).toBeNull()
    expect(screen.queryByRole("list", { name: "Notices" })).toBeNull()
  })

  it("groups the news by topic, with links, and lists all on demand", async () => {
    await show(CACHED)
    const news = within(section("What happened"))
    expect(news.getByRole("heading", { name: "A new plant" })).toBeVisible()
    expect(news.getByText("The company opened a plant.")).toBeVisible()
    const link = news.getByRole("link", { name: /Alpha opens a plant/ })
    expect(link).toHaveAttribute("href", "https://news.example/plant")
    expect(link).toHaveAttribute("rel", expect.stringContaining("noreferrer"))
    expect(news.queryByText("Alpha wins an order")).toBeNull()

    await user.click(
      news.getByRole("button", { name: "Show all 2 news items by session" })
    )
    expect(news.getByText("Alpha wins an order")).toBeVisible()
    expect(news.getByText("4 older items are left out.")).toBeVisible()
    expect(
      news.getByRole("heading", { name: /^Fri, 18 Dec 2026/ })
    ).toHaveTextContent("1 of 5")
    await user.click(
      news.getByRole("button", { name: "Hide the list by session" })
    )
    expect(news.queryByText("Alpha wins an order")).toBeNull()
  })

  it("has the statements under their sessions, and says why a figure is missing", async () => {
    await show(CACHED)
    const reaction = within(section("How the price reacted"))
    const rows = reaction
      .getAllByRole("row")
      .slice(2)
      .map((row) =>
        [...row.children].map((cell) => cell.textContent.trim()).join(" | ")
      )
    expect(rows).toEqual([
      "Mon, 21 Dec 2026 | 1 | +1.25% | no prices of SPY | not known yet | too few days",
      "21 Dec 2026: The newest day is open.",
      "Fri, 18 Dec 2026 | 5 | +2.75% | +1.48% | +1.27% | -1.38% | +0.97% | -2.35% | 3.31",
      "18 Dec 2026: The stock rose by 2.75%.",
      "21 Dec 2026, 18 Dec 2026: Both days were stronger than the index.",
    ])
    for (const name of ["News session", "Next 3 sessions"]) {
      expect(reaction.getByRole("columnheader", { name })).toBeVisible()
    }
    expect(reaction.getByText("They only coincided.")).toBeVisible()
  })

  it("shows the outlook with its base rate, and the rest of the explanation", async () => {
    await show(CACHED)
    const text = section("Explanation")
    for (const part of [
      "65% that the close in 20 sessions is above today's close.",
      "Base rate: 54.3% of 300 cases, from days with Trend + Pullback.",
      "The price came back to its average.",
      "The market is weak.",
      "Sales grow faster than elsewhere.",
      "Cases like this did slightly worse than the baseline.",
      "Written by Claude Sonnet 5.6",
    ]) {
      expect(text).toHaveTextContent(part)
    }
    expect(screen.queryByText("Only a sample.")).toBeNull()
  })

  it("shows what to watch, the ratings, the signals and the report", async () => {
    await show(CACHED)
    const watch = section("What to watch")
    expect(watch).toHaveTextContent("The earnings report.")
    expect(watch).toHaveTextContent(
      "The setup fails on a close below 1,201.46 (20-day average)."
    )
    const chip = within(section("Ratings")).getByRole("img", {
      name: /^Long-term: 71 of 100/,
    })
    expect(chip).toHaveStyle({ backgroundColor: "rgb(1, 200, 90)" })
    expect(section("Ratings")).toHaveTextContent("71.4, with signs of 60.2")
    expect(section("Ratings")).toHaveTextContent("Strategy: Long-term")
    expect(section("Ratings")).toHaveTextContent(
      "88.2, from figures downloaded"
    )
    expect(section("Active signals")).toHaveTextContent("T1UptrendP1Dip")
    expect(section("Warning signs")).toHaveTextContent("W1Downtrend")
    expect(within(section("Warning signs")).getByText("W1")).toHaveClass(
      "bg-sign-warning"
    )
    expect(screen.getByText("Thu, 24 Dec 2026")).toBeVisible()
  })

  it.each([
    { warnings: [], text: "Warning signsNo warning sign is active." },
    // As in a check from before the warning signs.
    { warnings: null, text: null },
  ])("says when no warning sign is active: $warnings", async (entry) => {
    const { rated } = CHECK
    if (!rated) throw new Error("no ratings")
    await show({ ...CACHED, rated: { ...rated, warnings: entry.warnings } })
    expect(section("Active signals")).toBeVisible()
    const warnings = screen.queryByRole("region", { name: "Warning signs" })
    expect(warnings?.textContent ?? null).toBe(entry.text)
  })

  it("names the retired ratings of an older check", async () => {
    const [rating] = CACHED.rated?.ratings ?? []
    if (!CACHED.rated || !rating) throw new Error("no ratings")
    const name = "Best entry (retired on 2026-12-25)"
    const old = { ...rating, id: "best_entry", name }
    await show({
      ...CACHED,
      rated: { ...CACHED.rated, best_strategy: null, ratings: [old] },
    })
    expect(section("Ratings")).toHaveTextContent(name)
    // Nothing is known about the strategies of that day.
    expect(section("Ratings")).not.toHaveTextContent("Strategy")
  })

  it("marks a sample once", async () => {
    await show({
      ...CACHED,
      written: CACHED.written && { ...CACHED.written, explanation: SAMPLE },
    })
    expect(screen.getAllByText("Only a sample.")).toHaveLength(1)
  })

  it("says why there is no quality rating", async () => {
    await show({
      ...CACHED,
      rated: CACHED.rated && {
        ...CACHED.rated,
        quality: null,
        no_quality_reason: "It is not in the preset.",
      },
    })
    expect(section("Ratings")).toHaveTextContent(
      "No quality rating. It is not in the preset."
    )
  })
})

describe("the other results", () => {
  it("an unrated stock has its news and prices, and the reason", async () => {
    await show(UNRATED)
    expect(screen.getByText("Not rated: Price too low")).toBeVisible()
    expect(
      screen.getByText("This stock has no rating, so nothing was written.")
    ).toBeVisible()
    // Without topics all items are listed at once.
    expect(section("What happened")).toHaveTextContent("Alpha wins an order")
    expect(section("How the price reacted")).toHaveTextContent("+2.75%")
    for (const name of ["Explanation", "What to watch", "Ratings"]) {
      expect(screen.queryByRole("region", { name })).toBeNull()
    }
  })

  it.each(["not_written", "failed"] as const)(
    "%s: the reason and everything that code computed",
    async (state) => {
      await show({
        ...CHECK,
        state,
        message: "Nothing could be written: the limit is reached.",
        written: null,
      })
      expect(
        screen.getByText("Nothing could be written: the limit is reached.")
      ).toBeVisible()
      expect(section("Ratings")).toBeVisible()
      expect(section("What to watch")).toHaveTextContent("1,201.46")
      expect(section("What happened")).toHaveTextContent("Alpha wins an order")
      expect(screen.queryByRole("region", { name: "Explanation" })).toBeNull()
    }
  )

  it("no news", async () => {
    await show({ ...UNRATED, news: [], reactions: [], news_left_out: null })
    expect(screen.getAllByText(META.check.no_news)).toHaveLength(2)
    expect(
      screen.queryByRole("table", { name: "How the price reacted" })
    ).toBeNull()
  })

  it("an unknown ticker: the reason, and the search box is ready", async () => {
    const detail = "There are no prices for ZZZZ. Check the ticker."
    open("/backtest", {
      "GET /api/stocks/ZZZZ/check": ok(neverChecked("ZZZZ")),
      "POST /api/stocks/ZZZZ/check": httpError(404, detail),
    })
    await user.type(box(), "zzzz")
    await user.click(headerButton())
    expect(await screen.findByRole("alert")).toHaveTextContent(detail)
    await waitFor(() => {
      expect(box()).toHaveFocus()
    })
    expect(screen.queryByRole("button", { name: "Check now" })).toBeNull()
    expect(headerButton()).toBeEnabled()
  })

  it("a refused check: the reason above the stored one", async () => {
    const detail = "A scan is running. Try again when it is done."
    await show(CACHED, { [POST]: httpError(409, detail) })
    await user.click(screen.getByRole("button", { name: "Refresh" }))
    expect(await screen.findByRole("alert")).toHaveTextContent(detail)
    expect(screen.getByText(/This is a stored check/)).toBeVisible()
    expect(section("What happened")).toBeVisible()
    expect(box()).not.toHaveFocus()
  })

  it("a refused check without a stored one can be tried again", async () => {
    open("/check/AAA", { [POST]: httpError(409, "A scan is running.") })
    await user.click(await screen.findByRole("button", { name: "Check now" }))
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "A scan is running."
    )
    expect(screen.getByRole("button", { name: "Check now" })).toBeEnabled()
  })

  it("a stored check that cannot be loaded", async () => {
    open("/check/AAA", { [GET]: httpError(500, "The disk is full.") })
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The check could not be loadedThe disk is full."
    )
  })
})
