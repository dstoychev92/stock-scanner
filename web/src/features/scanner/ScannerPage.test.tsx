import { act, cleanup, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { useLocation } from "react-router"
import { beforeEach, describe, expect, it, vi } from "vitest"

import type { Meta, Scan } from "@/api/types"
import {
  type Answer,
  fakeApi,
  fakeNews,
  httpError,
  META,
  ok,
  renderApp,
} from "@/test/fakeApi"
import { BACKTEST } from "@/test/fakeBacktest"
import { stockEndpoints } from "@/test/fakeExplanations"
import { EXCLUDED, LONG_TERM_STOCK, STOCKS } from "@/test/fakeStocks"

// The chart has its own tests.
vi.mock("./chart/PriceChart", () => ({ PriceChart: () => <p>the chart</p> }))

const user = userEvent.setup()
const GOOD = META.signals.filter(({ kind }) => kind === "good")

beforeEach(() => {
  // jsdom has no layout: without a height no row would be in view.
  vi.spyOn(Element.prototype, "clientHeight", "get").mockReturnValue(800)
  setWindow({ hasRoom: true })
})

function setWindow({ hasRoom }: { hasRoom: boolean }) {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query.includes("min-width") && hasRoom,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }))
}

function Address() {
  return <output data-testid="address">{useLocation().search}</output>
}

async function open(
  search = "",
  scan: Scan = STOCKS,
  meta: Meta = META,
  backtest: Answer = ok(BACKTEST),
  endpoints: Parameters<typeof fakeApi>[0] = {}
) {
  const fetchMock = fakeApi({
    "GET /api/backtest/latest": backtest,
    "GET /api/meta": ok(meta),
    "GET /api/scan/latest": ok(scan),
    ...stockEndpoints(scan.rows),
    ...endpoints,
  })
  renderApp(`/scanner${search}`, <Address />)
  await screen.findByRole("region", { name: "Filters" })
  return fetchMock
}

const table = () => screen.getByRole("treegrid", { name: "Rated stocks" })
/** The rows without the header. */
const rows = () => within(table()).getAllByRole("row").slice(1)
const tickers = () =>
  within(table())
    .queryAllByRole("row")
    .slice(1)
    .map((row) => /^\d+(BRK\.B|[A-Z]{3})/.exec(row.textContent)?.[1])
const ranks = () =>
  rows().map((row) => within(row).getAllByRole("cell")[0]?.textContent)
const row = (ticker: string) => {
  const found = rows()[tickers().indexOf(ticker)]
  if (!found) throw new Error(`no row for ${ticker}`)
  return found
}
const openDetails = (ticker: string) =>
  user.click(screen.getByRole("button", { name: `More about ${ticker}` }))
const expandButton = (ticker: string) =>
  screen.getByRole("button", { name: `All strategies of ${ticker}` })
/** What an expanded row shows below itself. */
const lines = (ticker: string) =>
  within(within(table()).getByRole("list", { name: `Strategies of ${ticker}` }))
const isExpanded = (ticker: string) =>
  within(table()).queryByRole("list", { name: `Strategies of ${ticker}` }) !==
  null
const header = (name: RegExp) => {
  const [headers] = within(table()).getAllByRole("row")
  if (!headers) throw new Error("no headers")
  return within(headers).getByRole("button", { name })
}
const count = () => screen.getByText(/^[\d,]+ of [\d,]+$/).textContent
const details = (ticker: string) =>
  screen.getByRole("complementary", { name: `Details of ${ticker}` })
const rankBy = (name: string) =>
  user.click(
    within(screen.getByRole("radiogroup", { name: "Rank by" })).getByRole(
      "radio",
      { name }
    )
  )
const choose = async (label: string, option: string) => {
  await user.click(screen.getByRole("combobox", { name: label }))
  await user.click(await screen.findByRole("option", { name: option }))
}
const search = () => screen.getByRole("searchbox")
const minimum = () => screen.getByRole("spinbutton", { name: "Min rating" })
const expectAddress = (expected: string) =>
  waitFor(() => {
    expect(screen.getByTestId("address")).toHaveTextContent(expected, {
      normalizeWhitespace: false,
    })
  })

/** DDD without a rank, on the last place of every order. */
function unranked(outside_list: boolean, failed_filters: string[]): Scan {
  const place = { rank: null, position: 5 }
  const { short_term, medium_term, long_term } = LONG_TERM_STOCK.ratings
  const held = {
    ...LONG_TERM_STOCK,
    best: { ...LONG_TERM_STOCK.best, ...place },
    ratings: {
      short_term: { ...short_term, ...place },
      medium_term: { ...medium_term, ...place },
      long_term: { ...long_term, ...place },
    },
    unranked: { outside_list, failed_filters },
  }
  return { ...STOCKS, rows: [held, ...STOCKS.rows] }
}

describe("held stocks without a rank", () => {
  const marks = () =>
    within(table()).queryAllByRole("button", {
      name: /^(NOT IN LIST|FILTERED)/,
    })
  const last = () => rows().at(-1)

  it("come after the ranked ones, whatever their rating", async () => {
    await open("", unranked(true, []))
    expect(ranks()).toEqual(["1", "2", "3", "4", "–"])
    expect(last()).toHaveTextContent("DDD")
    const [mark, ...others] = marks()
    expect(others).toEqual([])
    expect(last()).toContainElement(mark ?? null)
    expect(mark).toHaveAccessibleName("NOT IN LIST: Not in the scanned list")
  })

  it("tell which filters they fail, on hover", async () => {
    await open("", unranked(false, ["price"]))
    const [mark, ...others] = marks()
    if (!mark) throw new Error("no mark")
    expect(others).toEqual([])
    expect(mark).toHaveTextContent("FILTERED")
    await user.hover(mark)
    const hint = await screen.findByRole("tooltip")
    const reason = META.exclusion_reasons.find(({ id }) => id === "price")?.name
    expect(hint).toHaveTextContent(`Fails the filters: ${reason ?? "?"}`)
    expect(hint).toHaveTextContent(META.held.fails_filters.description)
  })

  it("can have both marks", async () => {
    await open("", unranked(true, ["price"]))
    expect(marks()).toHaveLength(2)
  })

  it("ranked stocks have none", async () => {
    await open()
    expect(marks()).toEqual([])
  })

  it("are marked among the excluded ones without a price", async () => {
    const excluded = EXCLUDED.map((stock) => ({
      ...stock,
      outside_list: stock.ticker === "YYY",
    }))
    await open("?view=excluded", { ...STOCKS, excluded })
    const list = await screen.findByRole("grid", { name: "Excluded stocks" })
    expect(
      within(list).getAllByRole("button", { name: /^NOT IN LIST/ })
    ).toHaveLength(1)
  })
})

describe("the table", () => {
  it("shows the stocks in rank order", async () => {
    await open()
    expect(tickers()).toEqual(["AAA", "CCC", "BRK.B", "BBB"])
    expect(ranks()).toEqual(["1", "2", "3", "4"])
    expect(table()).toHaveAttribute("aria-rowcount", "5")

    const first = within(row("AAA"))
    expect(first.getByText("Alpha Works")).toBeVisible()
    expect(first.getByText("Energy")).toBeVisible()
    expect(first.getByText("1,250.50")).toBeVisible()
    // One rating only, that of the strategy that fits best.
    expect(first.getByText("Short-term")).toBeVisible()
    expect(
      first.getByRole("img", { name: "Short-term: 80 of 100" })
    ).toHaveStyle({ backgroundColor: "rgb(1, 200, 90)" })
    expect(first.queryByRole("img", { name: /^(Medium|Long)-term/ })).toBeNull()
    expect(
      within(row("CCC")).getByRole("img", { name: "Medium-term: 77 of 100" })
    ).toBeVisible()
    expect(
      within(row("BBB")).getByRole("img", { name: "No strategy fits" })
    ).toHaveTextContent("–")
    // By group, not as the API lists them.
    expect(
      first.getAllByRole("listitem").map((tag) => tag.textContent)
    ).toEqual(["T1", "P1", "V1"])
  })

  it("marks its rating as not confirmed, without a click", async () => {
    await open("?rank=long_term")
    const mark = await within(row("AAA")).findByRole("link", {
      name: "Not confirmed by the backtest",
    })
    expect(mark).toBeVisible()
    expect(mark).toHaveAttribute("href", "/backtest?show=ratings&horizon=20")
    expect(
      within(table()).getAllByRole("link", { name: /by the backtest/ })
    ).toHaveLength(4)
    act(() => {
      mark.focus()
    })
    expect(await screen.findByRole("tooltip")).toHaveTextContent(
      "The check of long_term, 20, all.Only the signs are tested."
    )
  })

  it("marks only the stocks that a strategy fits", async () => {
    await open()
    expect(
      await within(row("AAA")).findByRole("link", {
        name: "Confirmed by the backtest",
      })
    ).toBeVisible()
    expect(within(row("BBB")).queryByRole("link")).toBeNull()
  })

  it("explains a signal tag", async () => {
    await open()
    await user.hover(within(row("AAA")).getByText("P1"))
    expect(await screen.findByRole("tooltip")).toHaveTextContent("Dip. Dipped.")
  })

  /** Opens the page with this many signals, all of them active for AAA. */
  async function openWithSignals(count: number) {
    const [first, ...others] = STOCKS.rows
    if (!first) throw new Error("no stocks")
    const extra = Array.from({ length: count - GOOD.length }, (_, index) => ({
      id: `M${index + 1}`,
      kind: "good" as const,
      group: "momentum" as const,
      name: `Name of M${index + 1}`,
      description: "",
    }))
    const signals = [...GOOD, ...extra]
    const all = { ...first, signals: signals.map(({ id }) => id) }
    await open("", { ...STOCKS, rows: [all, ...others] }, { ...META, signals })
    return signals
  }

  it("adds what followed the sign in the past", async () => {
    await open()
    // The backtest is loaded for the marks of the ratings too.
    await within(row("AAA")).findByRole("link", { name: /by the backtest/ })
    await user.hover(within(row("AAA")).getByText("P1"))
    expect(await screen.findByRole("tooltip")).toHaveTextContent(
      "Dip. Dipped.After P1."
    )
  })

  it("tells warning signs from good ones by colour and by form", async () => {
    await open()
    const badges = within(row("CCC")).getAllByRole("listitem")
    expect(badges.map((badge) => badge.textContent)).toEqual([
      "T1",
      "Warning sign W1",
    ])
    const good = within(row("CCC")).getByText("T1")
    const warning = within(row("CCC")).getByText("W1")
    expect(good).toHaveClass("bg-sign-good", "text-sign-good-foreground")
    expect(warning).toHaveClass(
      "bg-sign-warning",
      "text-sign-warning-foreground"
    )
    expect(within(good).queryByTestId("warning-mark")).toBeNull()
    expect(within(warning).getByTestId("warning-mark")).toBeInTheDocument()
    await user.hover(warning)
    expect(await screen.findByRole("tooltip")).toHaveTextContent(
      "Downtrend. Going down."
    )
  })

  it("says when no sign is active", async () => {
    await open()
    expect(
      within(row("BBB")).getByRole("img", { name: "No active sign" })
    ).toHaveTextContent("–")
  })

  it("shows a scan from before the warning signs", async () => {
    const rows = STOCKS.rows.map((stock) => ({ ...stock, warnings: null }))
    await open("?stock=CCC", { ...STOCKS, rows })
    expect(
      within(row("CCC"))
        .getAllByRole("listitem")
        .map((tag) => tag.textContent)
    ).toEqual(["T1"])
    expect(
      within(details("CCC")).getByRole("region", { name: "Warning signs" })
    ).toHaveTextContent("Warning signs were not stored with this scan.")
  })

  it("has room for the tags of nine signals", async () => {
    const signals = await openWithSignals(9)
    const tags = within(row("AAA")).getAllByRole("listitem")
    expect(tags.map((tag) => tag.textContent)).toEqual(
      signals.map(({ id }) => id)
    )
  })

  it("puts the tags that do not fit behind +n", async () => {
    const signals = await openWithSignals(10)
    expect(within(row("AAA")).getAllByRole("listitem")).toHaveLength(9)
    const more = within(row("AAA")).getByRole("button", {
      name: "+2 more signs",
    })
    // The rows are not tab stops, except the selected one.
    expect(more).toHaveAttribute("tabindex", "-1")
    await user.click(row("AAA"))
    expect(more).toHaveAttribute("tabindex", "0")
    act(() => {
      more.focus()
    })
    const list = await screen.findByRole("tooltip")
    for (const { id, name } of signals) {
      expect(list).toHaveTextContent(`${id} ${name}`)
    }
  })

  it("says that warning signs are behind the +n", async () => {
    const [first, ...others] = STOCKS.rows
    if (!first) throw new Error("no stocks")
    const extra = GOOD.map((sign) => ({ ...sign, id: `M${sign.id[0]}` }))
    const signals = [...GOOD, ...extra.slice(0, 3), ...META.signals.slice(4)]
    const busy = {
      ...first,
      signals: signals
        .filter(({ kind }) => kind === "good")
        .map(({ id }) => id),
      warnings: ["W1", "W2"],
    }
    await open("", { ...STOCKS, rows: [busy, ...others] }, { ...META, signals })
    // Seven good ones, and no room for both warnings.
    expect(within(row("AAA")).getAllByRole("listitem")).toHaveLength(8)
    const more = within(row("AAA")).getByRole("button", {
      name: "+2 more signs, with warning signs",
    })
    expect(more).toHaveClass("bg-sign-warning")
    expect(within(more).getByTestId("warning-mark")).toBeInTheDocument()
    act(() => {
      more.focus()
    })
    const list = await screen.findByRole("tooltip")
    expect(list).toHaveTextContent("W1 Downtrend")
    expect(list).toHaveTextContent("W2 Breakdown")
  })

  it("says how many stocks are signs-only", async () => {
    await open()
    act(() => {
      screen.getByRole("button", { name: "2 signs only" }).focus()
    })
    expect(await screen.findByRole("tooltip")).toHaveTextContent(
      "The signs alone."
    )
  })

  it("says when all of them are, also beside the excluded stocks", async () => {
    await open("?view=excluded", {
      ...STOCKS,
      signs_only: true,
      signs_only_count: 4,
    })
    act(() => {
      screen.getByRole("button", { name: "Signs only" }).focus()
    })
    expect(await screen.findByRole("tooltip")).toHaveTextContent(
      "No stock has company figures."
    )
  })

  it("says nothing about it when every stock has a quality rating", async () => {
    await open("", { ...STOCKS, signs_only_count: 0 })
    expect(
      screen.queryByRole("button", { name: /^\d* ?signs only$/i })
    ).toBeNull()
  })

  it("marks the ratings of a signs-only stock", async () => {
    await open("?rank=medium_term")
    const chip = within(row("BRK.B")).getByRole("img", {
      name: "Medium-term: 25 of 100, signs only",
    })
    expect(chip).toHaveTextContent("25S")
    expect(within(row("AAA")).queryByRole("img", { name: /only/ })).toBeNull()

    const mark = chip.closest("button")
    expect(mark).toHaveAttribute("tabindex", "-1")
    await user.click(row("BRK.B"))
    expect(mark).toHaveAttribute("tabindex", "0")
    act(() => {
      mark?.focus()
    })
    expect(await screen.findByRole("tooltip")).toHaveTextContent(
      "Signs only. None are stored."
    )
  })

  it("names the rating column after what the list is ranked by", async () => {
    await open()
    expect(header(/^Strategy/)).toHaveTextContent(
      "Strategythat fits best, its rating"
    )
    await rankBy("Long-term")
    expect(header(/^Long-term/)).toHaveTextContent("Long-termits rating")
    expect(within(table()).queryByRole("button", { name: /^Str/ })).toBeNull()
    expect(
      within(row("AAA")).getByRole("img", { name: "Long-term: 56 of 100" })
    ).toHaveStyle({ backgroundColor: "rgb(1, 200, 90)" })
    // Also of a stock that the strategy does not fit.
    expect(
      within(row("BBB")).getByRole("img", { name: /^Long-term: 0 of 100/ })
    ).toBeVisible()
  })

  it("shows the quality rating, and a dash without one", async () => {
    await open()
    expect(
      within(row("AAA")).getByRole("img", { name: "Quality: 50 of 100" })
    ).toHaveStyle({ backgroundColor: "rgb(9, 200, 90)" })
    expect(within(row("AAA")).getByText("4/4")).toBeVisible()
    expect(within(row("CCC")).getByText("3/4")).toBeVisible()
    expect(
      within(row("BBB")).getByRole("img", { name: "Quality: not available" })
    ).toHaveTextContent("–")
  })

  it("sorts by quality, with the stocks without one always last", async () => {
    await open()
    await user.click(header(/Quality/))
    expect(tickers()).toEqual(["CCC", "AAA", "BBB", "BRK.B"])
    await expectAddress("?sort=quality")
    await user.click(header(/Quality/))
    expect(tickers()).toEqual(["AAA", "CCC", "BBB", "BRK.B"])
    await expectAddress("?sort=quality&dir=asc")
  })

  it("flags only a stock that reports soon", async () => {
    await open()
    const flags = within(table()).getAllByRole("button", { name: /^EARN/ })
    expect(flags).toHaveLength(1)
    const [flag] = flags
    // In the colour and form of a warning.
    expect(flag).toHaveClass("bg-sign-warning")
    expect(flag?.querySelector("svg")).not.toBeNull()
    expect(row("AAA")).toContainElement(flag ?? null)
    expect(flag).toHaveAccessibleName(
      "EARN: Earnings report soon, Thu, 24 Dec 2026, in 3 sessions"
    )
    act(() => {
      flag?.focus()
    })
    expect(await screen.findByRole("tooltip")).toHaveTextContent(
      "Earnings report soon: Thu, 24 Dec 2026, in 3 sessions.It changes no rating."
    )
  })

  it("has four orders, that of the best strategy first", async () => {
    await open()
    expect(
      within(screen.getByRole("radiogroup", { name: "Rank by" }))
        .getAllByRole("radio")
        .map((radio) => radio.textContent)
    ).toEqual(["Best strategy", "Short-term", "Medium-term", "Long-term"])
    expect(screen.getByRole("radio", { name: "Best strategy" })).toBeChecked()
    await rankBy("Short-term")
    expect(tickers()).toEqual(["AAA", "BRK.B", "CCC", "BBB"])
    await rankBy("Long-term")
    expect(tickers()).toEqual(["AAA", "CCC", "BRK.B", "BBB"])
    await rankBy("Best strategy")
    await expectAddress("")
  })

  it("ranks by another rating", async () => {
    await open()
    await rankBy("Medium-term")
    // Equal ratings share a rank. The API says which of them comes first.
    expect(tickers()).toEqual(["CCC", "AAA", "BRK.B", "BBB"])
    expect(ranks()).toEqual(["1", "2", "3", "3"])
    await expectAddress("?rank=medium_term")
  })

  it("sorts by its headers, equal values by ticker", async () => {
    await open()
    await user.click(header(/Close/))
    expect(tickers()).toEqual(["AAA", "BRK.B", "BBB", "CCC"])
    await user.click(header(/Close/))
    expect(tickers()).toEqual(["BBB", "CCC", "BRK.B", "AAA"])
    expect(ranks()).toEqual(["4", "2", "3", "1"])
    expect(
      within(table()).getByRole("columnheader", { name: /Close/ })
    ).toHaveAttribute("aria-sort", "ascending")
    await user.click(header(/Sector/))
    expect(tickers()).toEqual(["AAA", "BRK.B", "CCC", "BBB"])
    await user.click(header(/Ticker/))
    expect(tickers()).toEqual(["AAA", "BBB", "BRK.B", "CCC"])
    await user.click(header(/Ticker/))
    expect(tickers()).toEqual(["CCC", "BRK.B", "BBB", "AAA"])
    await expectAddress("?sort=ticker&dir=desc")
  })

  it("turns the order around on a click on the rating's header", async () => {
    await open("?rank=medium_term")
    expect(tickers()).toEqual(["CCC", "AAA", "BRK.B", "BBB"])
    await user.click(header(/Medium-term/))
    expect(tickers()).toEqual(["BBB", "BRK.B", "AAA", "CCC"])
  })
})

describe("the filters", () => {
  it("search the ticker and the name", async () => {
    await open()
    expect(count()).toBe("4 of 4")
    expect(screen.queryByRole("button", { name: "Clear filters" })).toBeNull()
    await user.type(search(), "ALPHA")
    expect(tickers()).toEqual(["AAA", "BBB"])
    expect(count()).toBe("2 of 4")
    await user.clear(search())
    await user.type(search(), "brk.b")
    expect(tickers()).toEqual(["BRK.B"])
    expect(ranks()).toEqual(["3"])
    await user.keyboard("{Escape}")
    expect(tickers()).toHaveLength(4)
  })

  it("choose a sector", async () => {
    await open()
    await choose("Sector", "Energy")
    expect(tickers()).toEqual(["AAA", "BRK.B"])
    await choose("Sector", "All sectors")
    expect(tickers()).toHaveLength(4)
  })

  it("choose a group with an active signal", async () => {
    await open()
    await choose("Signals", "Trend")
    expect(tickers()).toEqual(["AAA", "CCC"])
    await choose("Signals", "Breakout")
    expect(tickers()).toEqual([])
  })

  it("choose a warning sign, or the stocks without any", async () => {
    await open()
    await user.click(screen.getByRole("combobox", { name: "Signals" }))
    const part = await screen.findByRole("group", { name: "Warning signs" })
    expect(
      within(part)
        .getAllByRole("option")
        .map((option) => option.textContent)
    ).toEqual(["No warning signs", "Downtrend", "Breakdown"])
    await user.click(within(part).getByRole("option", { name: "Downtrend" }))
    expect(tickers()).toEqual(["CCC", "BRK.B"])
    await expectAddress("?warning=W1")

    // One filter: each choice replaces the one before.
    const filter = screen.getByRole("combobox", { name: "Signals" })
    await choose("Signals", "No warning signs")
    expect(tickers()).toEqual(["AAA", "BBB"])
    expect(filter).toHaveTextContent("No warning signs")
    await expectAddress("?warnings=none")
    await choose("Signals", "Trend")
    expect(tickers()).toEqual(["AAA", "CCC"])
    await expectAddress("?group=trend")
    await choose("Signals", "No warning signs")
    await choose("Signals", "Breakdown")
    expect(tickers()).toEqual(["BRK.B"])
    await expectAddress("?warning=W2")
    await choose("Signals", "No warning signs")
    await choose("Signals", "Any signals")
    expect(tickers()).toHaveLength(4)
    await expectAddress("")
    await choose("Signals", "No warning signs")
    await user.click(screen.getByRole("button", { name: "Clear filters" }))
    expect(tickers()).toHaveLength(4)
    await expectAddress("")
  })

  it("read the warning signs from the address", async () => {
    await open("?warnings=none&warning=W1")
    expect(screen.getByRole("combobox", { name: "Signals" })).toHaveTextContent(
      "No warning signs"
    )
    expect(tickers()).toEqual(["AAA", "BBB"])
    cleanup()
    await open("?group=trend&warnings=none")
    expect(screen.getByRole("combobox", { name: "Signals" })).toHaveTextContent(
      "Trend"
    )
    expect(tickers()).toEqual(["AAA", "CCC"])
    cleanup()
    // A good sign is no choice of its own.
    await open("?warning=T1")
    expect(tickers()).toHaveLength(4)
    cleanup()
    await open("?warning=W2")
    expect(screen.getByRole("combobox", { name: "Signals" })).toHaveTextContent(
      "Breakdown"
    )
    expect(tickers()).toEqual(["BRK.B"])
  })

  it("do not take an older scan for one without warning signs", async () => {
    const rows = STOCKS.rows.map((stock) => ({ ...stock, warnings: null }))
    await open("?warnings=none", { ...STOCKS, rows })
    expect(tickers()).toEqual([])
  })

  it("choose the strategy that fits best, or none", async () => {
    await open()
    await choose("Best strategy", "Short-term")
    expect(tickers()).toEqual(["AAA"])
    await expectAddress("?strategy=short_term")
    await choose("Best strategy", "Medium-term")
    expect(tickers()).toEqual(["CCC"])
    await choose("Best strategy", "Long-term")
    expect(tickers()).toEqual([])
    await choose("Best strategy", "No strategy fits")
    expect(tickers()).toEqual(["BRK.B", "BBB"])
    await expectAddress("?strategy=none")
    await user.click(screen.getByRole("button", { name: "Clear filters" }))
    expect(tickers()).toHaveLength(4)
    await expectAddress("")
  })

  it("read the best strategy from the address", async () => {
    await open("?strategy=medium_term")
    expect(
      screen.getByRole("combobox", { name: "Best strategy" })
    ).toHaveTextContent("Medium-term")
    expect(tickers()).toEqual(["CCC"])
  })

  it("set a minimum for the rating ranked by", async () => {
    await open()
    await rankBy("Long-term")
    await user.type(minimum(), "50")
    // CCC has 50 but for a rounding error.
    expect(tickers()).toEqual(["AAA", "CCC"])
    await rankBy("Medium-term")
    await user.clear(minimum())
    await user.type(minimum(), "70")
    expect(tickers()).toEqual(["CCC"])
    await user.clear(minimum())
    await user.type(minimum(), "700")
    expect(minimum()).toHaveValue(100)
  })

  it("work together and are cleared together", async () => {
    await open()
    await rankBy("Medium-term")
    await user.type(search(), "a")
    await choose("Sector", "Energy")
    await choose("Signals", "Volume")
    await user.type(minimum(), "30")
    expect(tickers()).toEqual(["AAA"])
    expect(count()).toBe("1 of 4")
    await expectAddress(
      "?rank=medium_term&q=a&sector=Energy&group=volume&min=30"
    )
    await user.click(screen.getByRole("button", { name: "Clear filters" }))
    expect(tickers()).toEqual(["CCC", "AAA", "BRK.B", "BBB"])
    expect(search()).toHaveValue("")
    expect(minimum()).toHaveValue(null)
    await expectAddress("?rank=medium_term")
  })

  it("say when nothing matches", async () => {
    await open()
    await user.type(search(), "zzz")
    expect(screen.getByText("No stock matches these filters.")).toBeVisible()
    expect(count()).toBe("0 of 4")
    const [, inTable] = screen.getAllByRole("button", { name: "Clear filters" })
    if (!inTable) throw new Error("no button in the table")
    await user.click(inTable)
    expect(tickers()).toHaveLength(4)
  })
})

describe("an expanded row", () => {
  it("opens and closes by a click anywhere on it, others stay open", async () => {
    await open()
    expect(expandButton("AAA")).toHaveAttribute("aria-expanded", "false")
    expect(row("AAA")).toHaveAttribute("aria-expanded", "false")
    await user.click(within(row("AAA")).getByText("Alpha Works"))
    expect(isExpanded("AAA")).toBe(true)
    expect(row("AAA")).toHaveAttribute("aria-expanded", "true")
    expect(screen.queryByRole("complementary")).toBeNull()
    await expectAddress("?open=AAA")

    await user.click(expandButton("CCC"))
    expect(isExpanded("CCC")).toBe(true)
    expect(expandButton("CCC")).toHaveAttribute("aria-expanded", "true")
    await expectAddress("?open=AAA+CCC")

    await user.click(within(row("AAA")).getByText("Energy"))
    expect(isExpanded("AAA")).toBe(false)
    expect(isExpanded("CCC")).toBe(true)
  })

  it("opens and closes with the keys", async () => {
    await open()
    table().focus()
    await user.keyboard("{Enter}")
    expect(isExpanded("AAA")).toBe(true)
    await user.keyboard("{ArrowDown} ")
    expect(table()).toHaveAttribute("aria-activedescendant", row("CCC").id)
    expect(isExpanded("CCC")).toBe(true)
    await user.keyboard(" ")
    expect(isExpanded("CCC")).toBe(false)
    expect(isExpanded("AAA")).toBe(true)
    expect(screen.queryByRole("complementary")).toBeNull()

    // Only the controls of that row are tab stops, first its arrow.
    expandButton("CCC").focus()
    await user.keyboard("{Enter}")
    expect(isExpanded("CCC")).toBe(true)
    expect(expandButton("AAA")).toHaveAttribute("tabindex", "-1")
  })

  it("has its controls as tab stops, from the arrow to More", async () => {
    await open("?open=AAA")
    await lines("AAA").findAllByRole("link")
    table().focus()
    await user.keyboard("{ArrowDown}{ArrowUp}")
    const inRow = [...table().querySelectorAll("tbody")]
      .flatMap((body) => [
        ...body.querySelectorAll<HTMLElement>("a, button, [tabindex]"),
      ])
      .filter((element) => element.tabIndex >= 0)
    const rowsWithStops = new Set(
      inRow.map((element) => element.closest("tbody"))
    )
    expect(rowsWithStops.size).toBe(1)
    expect(inRow[0]).toBe(expandButton("AAA"))
    const more = screen.getByRole("button", { name: "More about AAA" })
    // Then come the controls of the expanded part, last the plan of the last strategy.
    expect(inRow.indexOf(more)).toBeGreaterThan(0)
    expect(inRow.at(-1)).toBe(
      screen.getByRole("button", { name: "How to act on AAA: Long-term" })
    )
    more.focus()
    await user.tab()
    expect(
      lines("AAA").getByText("Short-term").closest("[tabindex],button")
    ).toHaveFocus()
  })

  it("writes a rating just below the limit so that it does not read as one that fits", async () => {
    const [first, ...others] = STOCKS.rows
    if (!first) throw new Error("There is no stock.")
    const { long_term: rating } = first.ratings
    const near = {
      ...first,
      ratings: { ...first.ratings, long_term: { ...rating, rating: 59.87 } },
    }
    await open("?open=AAA&rank=long_term", {
      ...STOCKS,
      rows: [near, ...others],
    })
    expect(
      lines("AAA").getByRole("img", { name: "Long-term: 59.9 of 100" })
    ).toHaveTextContent("59.9")
    // The row itself keeps whole numbers.
    expect(
      within(row("AAA")).getByRole("img", { name: "Long-term: 60 of 100" })
    ).toBeVisible()
  })

  it("is not touched by More, nor by the link of the mark", async () => {
    await open("?open=CCC")
    await openDetails("AAA")
    expect(details("AAA")).toBeVisible()
    expect(isExpanded("AAA")).toBe(false)
    await openDetails("CCC")
    expect(details("CCC")).toBeVisible()
    expect(isExpanded("CCC")).toBe(true)
    await expectAddress("?stock=CCC&open=CCC")
    await user.click(
      await within(row("AAA")).findByRole("link", { name: /by the backtest/ })
    )
    expect(screen.queryByRole("treegrid")).toBeNull()
  })

  it("stays open in another order and behind a filter", async () => {
    await open("?open=AAA+nonsense")
    expect(isExpanded("AAA")).toBe(true)
    await rankBy("Medium-term")
    expect(isExpanded("AAA")).toBe(true)
    await user.type(search(), "copper")
    expect(isExpanded("AAA")).toBe(false)
    await user.clear(search())
    expect(isExpanded("AAA")).toBe(true)
  })

  it("shows each strategy with its rating, bar, mark and checklist", async () => {
    await open("?open=AAA")
    await lines("AAA").findAllByRole("link")
    const all = [
      ...(lines("AAA").getByText("fits best").closest("ul")?.children ?? []),
    ]
    expect(all.map((line) => line.textContent)).toEqual([
      "Short-termfits best· days800.0" +
        "Confirmed by the backtest (signs part only)" +
        "met: Entry trigger+50P1partly met: Uptrend behind it60% met+30T1How to act",
      "Medium-term· weeks58-4.2" +
        "Not confirmed by the backtest (signs part only)" +
        "partly met: Uptrend50% met+15T1partly met: Entry75% met+22.5P1" +
        "Quality +20How to act",
      "Long-term· months56+8.3" +
        "Not confirmed by the backtest (signs part only)" +
        "partly met: Long trend50% met+15T1" +
        "partly met: Accumulation69% met+20.8V1Quality +20How to act",
    ])
    const [bar, tick] =
      all[0]?.querySelectorAll<HTMLElement>("[aria-hidden] > [style]") ?? []
    expect(bar).toHaveStyle({
      width: "80%",
      backgroundColor: "rgb(1, 200, 90)",
    })
    expect(tick).toHaveStyle({ left: "60%" })
    expect(table()).toHaveTextContent(
      "A checklist of good signs. The line in each bar is at 60, from where on a strategy fits."
    )
  })

  it("says when nothing fits and when quality is missing", async () => {
    await open("?open=BRK.B")
    expect(lines("BRK.B").queryByText("fits best")).toBeNull()
    expect(
      lines("BRK.B").getAllByText("Signs only. None are stored.")
    ).toHaveLength(2)
    expect(
      lines("BRK.B").getByRole("img", {
        name: "Long-term: 25 of 100, signs only",
      })
    ).toBeVisible()
    expect(lines("BRK.B").queryByText("Quality")).toBeNull()
  })

  it("marks the long-term strategy when it fits best", async () => {
    await open("?open=DDD", {
      ...STOCKS,
      rows: [...STOCKS.rows, LONG_TERM_STOCK],
    })
    const best = lines("DDD").getByText("fits best").closest("li")
    expect(best).toHaveTextContent(/^Long-term/)
    expect(
      lines("DDD").getAllByRole("img", { name: /: 90 of 100/ })
    ).toHaveLength(1)
    // A sign that is missing adds nothing.
    expect(best).toHaveTextContent("not met: Accumulation0")
  })
})

describe("the selection", () => {
  it("follows the More button and the keys", async () => {
    await open()
    await openDetails("CCC")
    expect(row("CCC")).toHaveAttribute("aria-selected", "true")
    expect(details("CCC")).toBeVisible()
    await expectAddress("?stock=CCC")

    table().focus()
    await user.keyboard("{ArrowDown}")
    expect(details("BRK.B")).toBeVisible()
    expect(table()).toHaveAttribute("aria-activedescendant", row("BRK.B").id)
    await user.keyboard("{ArrowDown}{ArrowDown}{ArrowDown}")
    expect(details("BBB")).toBeVisible()
    await user.keyboard("{ArrowUp}")
    expect(details("BRK.B")).toBeVisible()

    await user.keyboard("{Escape}")
    expect(screen.queryByRole("complementary")).toBeNull()
    expect(table()).toHaveFocus()
    // The keys go on from there, and open no details by themselves.
    await user.keyboard("{ArrowUp}")
    expect(table()).toHaveAttribute("aria-activedescendant", row("CCC").id)
    expect(screen.queryByRole("complementary")).toBeNull()
  })

  it("starts at the selected stock and renders only the rows in view", async () => {
    const many = Array.from({ length: 200 }, (_, index) => {
      const [first] = STOCKS.rows
      if (!first) throw new Error("no stocks")
      const ticker = `T${String(index).padStart(3, "0")}`
      return { ...first, ticker }
    })
    await open("?stock=T150", { ...STOCKS, rows: many })
    const shown = within(table()).getAllByRole("row")
    expect(shown.length).toBeLessThan(60)
    expect(within(table()).getByText("T150")).toBeVisible()
    expect(details("T150")).toBeVisible()
  })

  it("covers the table in a narrow window", async () => {
    setWindow({ hasRoom: false })
    await open()
    await openDetails("CCC")
    const dialog = await screen.findByRole("dialog", { name: "Details of CCC" })
    await user.click(
      within(dialog).getByRole("button", { name: "Back to the list" })
    )
    expect(screen.queryByRole("dialog")).toBeNull()
    expect(table()).toHaveFocus()
  })
})

describe("the address", () => {
  it("is read when the page opens", async () => {
    await open(
      "?rank=medium_term&sort=close&dir=asc&q=a&sector=Energy&group=volume&min=20&stock=BRK.B"
    )
    expect(search()).toHaveValue("a")
    expect(screen.getByRole("combobox", { name: "Sector" })).toHaveTextContent(
      "Energy"
    )
    expect(screen.getByRole("combobox", { name: "Signals" })).toHaveTextContent(
      "Volume"
    )
    expect(minimum()).toHaveValue(20)
    expect(
      within(screen.getByRole("region", { name: "Filters" })).getByRole(
        "radio",
        { name: "Medium-term" }
      )
    ).toBeChecked()
    expect(tickers()).toEqual(["AAA"])
    // Its row is filtered out, but the link was to this stock.
    expect(details("BRK.B")).toBeVisible()
  })

  it("may hold nonsense", async () => {
    await open(
      "?rank=x&sort=y&group=z&strategy=q&min=abc&stock=NOPE&view=other"
    )
    expect(tickers()).toEqual(["AAA", "CCC", "BRK.B", "BBB"])
    expect(screen.queryByRole("complementary")).toBeNull()
  })

  it("resets the page when the section is opened again", async () => {
    await open("?q=alpha")
    expect(tickers()).toHaveLength(2)
    await user.click(screen.getByRole("link", { name: "Scanner" }))
    expect(tickers()).toHaveLength(4)
    expect(search()).toHaveValue("")
  })
})

describe("the excluded stocks", () => {
  it("are listed with the names of the reasons", async () => {
    await open()
    await user.click(screen.getByRole("radio", { name: "Excluded (2)" }))
    expect(
      screen.getByRole("region", { name: "Reasons for exclusion" })
    ).toHaveTextContent(/No price data\d+Price too low\d+/)
    const list = screen.getByRole("grid", { name: "Excluded stocks" })
    const [, first, second] = within(list).getAllByRole("row")
    expect(first).toHaveTextContent(
      "XXXXenoEnergy4.00Price too low, No price dataMore"
    )
    expect(second).toHaveTextContent("YYYYonderIndustrials–No price dataMore")
    expect(within(list).queryByText("Long-term")).toBeNull()
    expect(screen.queryByRole("radiogroup", { name: "Rank by" })).toBeNull()
    expect(count()).toBe("2 of 2")
    await expectAddress("?view=excluded")

    await user.type(search(), "yon")
    expect(count()).toBe("1 of 2")
    await user.clear(search())
    await choose("Sector", "Energy")
    expect(count()).toBe("1 of 2")
    expect(within(list).getByText("XXX")).toBeVisible()
  })
})

describe("the details", () => {
  it("show the ratings and how they come about", async () => {
    await open("?stock=AAA")
    const panel = within(details("AAA"))
    expect(panel.getByText("Alpha Works")).toBeVisible()
    expect(panel.getByText("1,250.50")).toBeVisible()
    expect(panel.getByText("Mon, 21 Dec 2026")).toBeVisible()

    const ratings = within(panel.getByRole("region", { name: "Ratings" }))
    for (const name of [
      "Short-term: 80 of 100",
      "Medium-term: 58 of 100",
      "Long-term: 56 of 100",
      "change over 5 sessions: +8.3",
      "change over 5 sessions: -4.2",
    ]) {
      expect(ratings.getByRole("img", { name })).toBeVisible()
    }
    const sums = screen.getByRole("region", { name: "Ratings" })
    expect(sums).toHaveTextContent(
      "partly met: Uptrend50% met+15T1partly met: Entry75% met+22.5P1Quality +20"
    )
    expect(ratings.getAllByText("fits best")).toHaveLength(1)
    expect(sums).toHaveTextContent("Strategy: Short-term")

    expect(
      panel
        .getAllByRole("region")
        .map((region) => region.getAttribute("aria-label"))
    ).toEqual([
      "Company",
      "Why this rating",
      "Outlook",
      "Ratings",
      "How to act",
      "Price chart",
      "Signals by group",
      "Warning signs",
      "Company quality",
      "Chance of gain (evidence)",
      "Earnings",
      "News",
      "After similar past cases",
      "History",
      "Indicator values",
    ])
    const breakdown = panel.getByRole("region", { name: "Signals by group" })
    expect(breakdown).toHaveTextContent("Pullback100")
    const signal = (name: string) =>
      within(breakdown).getByRole("button", { name }).closest("li")
    expect(signal("T1 Uptrend")).toHaveTextContent(/Uptrendactive$/)
    expect(signal("T2 Cross")).toHaveTextContent(/not active$/)
    expect(within(breakdown).getByText("T1")).toHaveClass("bg-sign-good")
    expect(within(breakdown).getByText("T2")).toHaveClass("bg-muted")
  })

  it("show the warning signs apart from the groups", async () => {
    await open("?stock=CCC")
    const part = within(
      within(details("CCC")).getByRole("region", { name: "Warning signs" })
    )
    const [active, other] = part.getAllByRole("listitem")
    expect(active).toHaveTextContent(/^W1 Downtrendactive$/)
    expect(part.getByText("W1")).toHaveClass("bg-sign-warning")
    expect(other).toHaveTextContent(/^W2 Breakdownnot active$/)
    expect(part.getByText("W2")).toHaveClass("bg-muted")
    act(() => {
      part.getByRole("button", { name: "Warning signs" }).focus()
    })
    expect(await screen.findByRole("tooltip")).toHaveTextContent("Only shown.")
  })

  it("explain a rating on keyboard focus", async () => {
    await open("?stock=AAA")
    const ratings = within(screen.getByRole("region", { name: "Ratings" }))
    await user.tab()
    ratings.getByRole("button", { name: "Medium-term" }).focus()
    expect(await screen.findByRole("tooltip")).toHaveTextContent(
      "A trend. Typical holding time: weeks."
    )
  })

  it("show the indicator values by their kind", async () => {
    await open("?stock=AAA")
    const values = screen.getByRole("region", { name: "Indicator values" })
    expect(values).toHaveTextContent("20-day average1,201.46")
    expect(values).toHaveTextContent("On-balance volume270.7M")
    expect(values).toHaveTextContent("Swing low–")
    expect(values).toHaveTextContent("Cross above zeroyes")
  })

  it("say that a rating is signs-only", async () => {
    await open("?stock=BRK.B")
    const ratings = screen.getByRole("region", { name: "Ratings" })
    expect(ratings).toHaveTextContent("Signs only. None are stored.")
    expect(ratings).toHaveTextContent("Strategy: No strategy fits")
    expect(ratings).not.toHaveTextContent("Quality")
    const quality = screen.getByRole("region", { name: "Company quality" })
    expect(quality).toHaveTextContent(
      /^Company qualityNo quality rating. None are stored.$/
    )
  })

  it("close with the button and with Escape", async () => {
    await open("?stock=AAA")
    await user.click(screen.getByRole("button", { name: "Close the details" }))
    expect(screen.queryByRole("complementary")).toBeNull()
    await openDetails("BBB")
    await user.keyboard("{Escape}")
    expect(screen.queryByRole("complementary")).toBeNull()
    await expectAddress("")
  })
})

describe("the company quality", () => {
  const section = () => screen.getByRole("region", { name: "Company quality" })
  const figures = () =>
    within(section())
      .getAllByRole("row")
      .slice(1)
      .map((entry) => [...entry.children].map((cell) => cell.textContent))

  it("lists all figures with what they were ranked among", async () => {
    await open("?stock=AAA")
    expect(
      within(section()).getByRole("img", { name: "Quality: 50 of 100" })
    ).toBeVisible()
    expect(section()).toHaveTextContent("4 of 4 figures available")
    expect(figures()).toEqual([
      ["Revenue growth", "12.5%", "75", "Whole preset(1,400)"],
      ["Cash flow sign", "positive", "60", "Energy(60)"],
      ["Debt level", "20.0%", "40", "Energy(60)"],
      ["Price to earnings", "25.50", "25", "Energy(55)"],
    ])
    expect(section()).toHaveTextContent(
      "Median price to earnings in Energy: 20.00. This company is at 1.28 times that."
    )
    expect(section()).toHaveTextContent(
      /Downloaded 22 Dec 2026.* quarter in the figures: ended 30 Sept? 2026; latest fiscal year: ended 31 Dec 2025/
    )
    expect(section()).toHaveTextContent("Relative to the others.")
    act(() => {
      within(section()).getByRole("button", { name: "Debt level" }).focus()
    })
    expect(await screen.findByRole("tooltip")).toHaveTextContent("Debt.")
  })

  it("shows a loss and a missing figure", async () => {
    await open("?stock=CCC")
    expect(figures()).toEqual([
      ["Revenue growth", "–", "not available"],
      ["Cash flow sign", "negative", "10", "Whole preset(1,400)"],
      ["Debt level", "0.0%", "100", "Materials(12)"],
      ["Price to earnings", "loss", "0", "Materials(12)"],
    ])
    expect(section()).toHaveTextContent(
      "Too few companies in Materials have a price to earnings for a median."
    )
  })
})

describe("too few company figures", () => {
  it("are listed with the reason instead of a rating", async () => {
    await open("?stock=BBB")
    const section = screen.getByRole("region", { name: "Company quality" })
    expect(section).toHaveTextContent("No quality rating. Only 1 of 4 figures.")
    expect(within(section).queryByRole("img")).toBeNull()
    expect(within(section).getAllByRole("row")).toHaveLength(5)
    expect(screen.getByRole("region", { name: "Ratings" })).toHaveTextContent(
      "Signs only. Only 1 of 4 figures."
    )
    expect(
      within(row("BBB")).getByRole("img", { name: "Quality: not available" })
    ).toHaveAttribute("title", "Only 1 of 4 figures.")
  })
})

describe("the earnings", () => {
  const section = () => screen.getByRole("region", { name: "Earnings" })

  it("have a date, and a flag if it is soon", async () => {
    await open("?stock=AAA")
    expect(section()).toHaveTextContent(
      "Next report Thu, 24 Dec 2026, in 3 sessionsEARN"
    )
    await openDetails("CCC")
    expect(section()).toHaveTextContent(
      /Next report Wed, 10 Feb 2027, in 34 sessions$/
    )
  })

  it("tell an unknown date from one that was never stored", async () => {
    await open("?stock=BRK.B")
    expect(section()).toHaveTextContent("No date known.")
    await openDetails("BBB")
    expect(section()).toHaveTextContent(
      "Earnings dates were not stored with this scan."
    )
  })
})

describe("the news", () => {
  const section = () => screen.getByRole("region", { name: "News" })
  // Without an explanation, whose claims have links and lists of their own.
  const NEWS = "GET /api/stocks/BBB/news"

  it("open in a new tab, and more on demand", async () => {
    const answers = (request: Request) => {
      const limit = Number(new URL(request.url).searchParams.get("limit"))
      return ok(fakeNews("BBB", Math.min(limit, 13), 13))
    }
    await open("?stock=BBB", STOCKS, META, ok(BACKTEST), { [NEWS]: answers })
    const link = await within(section()).findByRole("link", {
      name: "Headline 1",
    })
    expect(link).toHaveAttribute("href", "https://news.example/1")
    expect(link).toHaveAttribute("target", "_blank")
    expect(link).toHaveAttribute("rel", "noopener noreferrer")
    expect(section()).toHaveTextContent(/Wire · 22 Dec 2026/)
    expect(within(section()).getAllByRole("listitem")).toHaveLength(10)
    expect(section()).toHaveTextContent("10 of 13")
    await user.click(
      within(section()).getByRole("button", { name: "Show more" })
    )
    await waitFor(() => {
      expect(within(section()).getAllByRole("listitem")).toHaveLength(13)
    })
    expect(within(section()).queryByRole("button")).toBeNull()
  })

  it("without a web address are no link", async () => {
    const news = fakeNews("BBB", 1)
    const items = news.items.map((item) => ({ ...item, link: null }))
    await open("?stock=BBB", STOCKS, META, ok(BACKTEST), {
      [NEWS]: ok({ ...news, items }),
    })
    expect(await within(section()).findByText("Headline 1")).toBeVisible()
    expect(within(section()).queryByRole("link")).toBeNull()
  })

  it("say which stocks have any, and when they cannot be loaded", async () => {
    await open("?stock=BBB")
    expect(
      await within(section()).findByText(
        "No news is stored for this stock. News is for the top stocks only."
      )
    ).toBeVisible()
    cleanup()
    await open("?stock=BBB", STOCKS, META, ok(BACKTEST), {
      [NEWS]: httpError(500, "Broken."),
    })
    expect(await within(section()).findByRole("alert")).toHaveTextContent(
      "The news could not be loaded. Broken."
    )
  })
})

describe("the check of the ratings", () => {
  const marks = (area: HTMLElement) =>
    within(area).getAllByRole("link", { name: /by the backtest/ })

  it("is beside every rating in the details, also when confirmed", async () => {
    await open("?stock=AAA")
    const ratings = screen.getByRole("region", { name: "Ratings" })
    await within(ratings).findAllByRole("link")
    expect(marks(ratings).map((mark) => mark.textContent)).toEqual([
      "Confirmed by the backtest (signs part only)",
      "Not confirmed by the backtest (signs part only)",
      "Not confirmed by the backtest (signs part only)",
    ])
  })

  it("leads to the rating bands", async () => {
    await open("?rank=long_term")
    await user.click(
      await within(row("AAA")).findByRole("link", { name: /by the backtest/ })
    )
    expect(
      await screen.findByRole("table", { name: "Rating bands of Long-term" })
    ).toBeVisible()
  })

  it("is absent without a backtest", async () => {
    await open("?stock=AAA", STOCKS, META, httpError(404, "None."))
    await screen.findByText("None.")
    expect(screen.queryByRole("link", { name: /by the backtest/ })).toBeNull()
  })
})

describe("similar past cases", () => {
  const section = () =>
    screen.getByRole("region", { name: "After similar past cases" })
  const cases = () =>
    within(section())
      .getAllByRole("row")
      .slice(1)
      .map((entry) => [...entry.children].map((cell) => cell.textContent))
  const switchTo = (group: string, name: string) =>
    user.click(
      within(
        within(section()).getByRole("radiogroup", { name: group })
      ).getByRole("radio", { name })
    )

  it("show the baseline and the subjects of the stock", async () => {
    await open("?stock=AAA")
    await within(section()).findByRole("table")
    expect(cases().map(([name]) => name)).toEqual([
      "Baseline (all rated stocks)",
      "Trend + Pullback + Volume",
      "Medium-term 60 to under 70",
      "Long-term 50 to under 60",
      "T1Uptrend",
      "P1Dip",
      "V1Heavy",
    ])
    expect(cases()[1]).toEqual([
      "Trend + Pullback + Volume",
      "300",
      "+0.48%",
      "-0.56%",
      "-0.64%",
      "54.3%",
      "-7.30%",
    ])
    for (const note of BACKTEST.notes) {
      expect(within(section()).getByText(note)).toBeVisible()
    }
    expect(
      within(section()).getByRole("link", { name: "All statistics" })
    ).toHaveAttribute("href", "/backtest")
  })

  it("say when there are too few", async () => {
    await open("?stock=CCC")
    await within(section()).findByRole("table")
    expect(cases()[2]).toEqual([
      "Medium-term 70 to under 80",
      "3",
      "fewer than 30 cases",
    ])
  })

  it("switch the horizon and the days, also for the next stock", async () => {
    await open("?stock=AAA")
    await within(section()).findByRole("table")
    const mean = () => cases()[0]?.[2]
    expect(mean()).toBe("+1.04%")
    await switchTo("Sessions", "5")
    expect(mean()).toBe("+11.04%")
    await switchTo("Days", "Like today, good")
    expect(mean()).toBe("+31.04%")
    await openDetails("BBB")
    expect(cases()[1]?.[0]).toBe("No active signal")
    expect(mean()).toBe("+31.04%")
    await switchTo("Days", "All days")
    expect(mean()).toBe("+11.04%")
  })

  it("have no days to choose if today's market is unknown", async () => {
    await open("?stock=AAA", { ...STOCKS, market_regime: null })
    await within(section()).findByRole("table")
    expect(
      within(section()).queryByRole("radiogroup", { name: "Days" })
    ).toBeNull()
  })

  it("say when no backtest is stored or it cannot be loaded", async () => {
    await open("?stock=AAA", STOCKS, META, httpError(404, "None."))
    expect(await within(section()).findByText("None.")).toBeVisible()
    cleanup()
    await open("?stock=AAA", STOCKS, META, httpError(500, "Broken."))
    await waitFor(() => {
      expect(within(section()).getByRole("alert")).toHaveTextContent(
        "The backtest could not be loaded. Broken."
      )
    })
  })
})
