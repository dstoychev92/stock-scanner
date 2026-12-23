import { act, cleanup, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { useLocation } from "react-router"
import { beforeEach, describe, expect, it, vi } from "vitest"

import type { Meta, Scan } from "@/api/types"
import {
  type Answer,
  CHART,
  fakeApi,
  httpError,
  META,
  ok,
  renderApp,
} from "@/test/fakeApi"
import { BACKTEST } from "@/test/fakeBacktest"
import { STOCKS } from "@/test/fakeStocks"

// The chart has its own tests.
vi.mock("./chart/PriceChart", () => ({ PriceChart: () => <p>the chart</p> }))

const user = userEvent.setup()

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
  backtest: Answer = ok(BACKTEST)
) {
  fakeApi({
    "GET /api/backtest/latest": backtest,
    "GET /api/meta": ok(meta),
    "GET /api/scan/latest": ok(scan),
    ...Object.fromEntries(
      scan.rows.map(({ ticker }) => [
        `GET /api/stocks/${ticker}/chart`,
        ok({ ...CHART, ticker }),
      ])
    ),
  })
  renderApp(`/scanner${search}`, <Address />)
  await screen.findByRole("region", { name: "Filters" })
}

const table = () => screen.getByRole("grid", { name: "Rated stocks" })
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
const header = (name: RegExp) => within(table()).getByRole("button", { name })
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
    expect(
      first.getByRole("img", { name: "All groups: 60 of 100" })
    ).toHaveStyle({ backgroundColor: "rgb(1, 200, 90)" })
    expect(
      first.getByRole("img", { name: "change over 5 sessions: +8.3" })
    ).toHaveTextContent("+8.3")
    expect(
      first.getByRole("img", { name: "change over 5 sessions: -4.2" })
    ).toBeVisible()
    // By group, not as the API lists them.
    expect(
      first.getAllByRole("listitem").map((tag) => tag.textContent)
    ).toEqual(["T1", "P1", "V1"])
    expect(
      within(row("CCC")).getByRole("img", {
        name: "change over 5 sessions: unknown",
      })
    ).toHaveTextContent("–")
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
    const extra = Array.from(
      { length: count - META.signals.length },
      (_, index) => ({
        id: `M${index + 1}`,
        group: "momentum" as const,
        name: `Name of M${index + 1}`,
        description: "",
      })
    )
    const signals = [...META.signals, ...extra]
    const all = { ...first, signals: signals.map(({ id }) => id) }
    await open("", { ...STOCKS, rows: [all, ...others] }, { ...META, signals })
    return signals
  }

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
      name: "+2 more signals",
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

  it("always says that the ratings are timing-only", async () => {
    await open("?view=excluded")
    act(() => {
      screen.getByRole("button", { name: "Timing only" }).focus()
    })
    expect(await screen.findByRole("tooltip")).toHaveTextContent(
      "Ratings are timing-only: company quality is not part of them yet."
    )
  })

  it("ranks by the other rating", async () => {
    await open()
    await rankBy("Best entry")
    // Equal ratings share a rank and are ordered by ticker.
    expect(tickers()).toEqual(["CCC", "AAA", "BBB", "BRK.B"])
    expect(ranks()).toEqual(["1", "2", "3", "3"])
    await expectAddress("?rank=best_entry")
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

  it("ranks by the rating whose header is clicked", async () => {
    await open()
    await user.click(header(/Best entry/))
    expect(tickers()).toEqual(["CCC", "AAA", "BBB", "BRK.B"])
    expect(screen.getByRole("radio", { name: "Best entry" })).toBeChecked()
    await user.click(header(/Best entry/))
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
    await choose("Signal group", "Trend")
    expect(tickers()).toEqual(["AAA", "CCC"])
    await choose("Signal group", "Breakout")
    expect(tickers()).toEqual([])
  })

  it("set a minimum for the rating ranked by", async () => {
    await open()
    await user.type(minimum(), "50")
    // CCC has 50 but for a rounding error.
    expect(tickers()).toEqual(["AAA", "CCC"])
    await rankBy("Best entry")
    await user.clear(minimum())
    await user.type(minimum(), "70")
    expect(tickers()).toEqual(["CCC"])
    await user.clear(minimum())
    await user.type(minimum(), "700")
    expect(minimum()).toHaveValue(100)
  })

  it("work together and are cleared together", async () => {
    await open()
    await rankBy("Best entry")
    await user.type(search(), "a")
    await choose("Sector", "Energy")
    await choose("Signal group", "Volume")
    await user.type(minimum(), "30")
    expect(tickers()).toEqual(["AAA"])
    expect(count()).toBe("1 of 4")
    await expectAddress(
      "?rank=best_entry&q=a&sector=Energy&group=volume&min=30"
    )
    await user.click(screen.getByRole("button", { name: "Clear filters" }))
    expect(tickers()).toEqual(["CCC", "AAA", "BBB", "BRK.B"])
    expect(search()).toHaveValue("")
    expect(minimum()).toHaveValue(null)
    await expectAddress("?rank=best_entry")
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

describe("the selection", () => {
  it("follows clicks and keys", async () => {
    await open()
    await user.click(row("CCC"))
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
    await user.keyboard("{Enter}")
    expect(details("BRK.B")).toBeVisible()
  })

  it("starts with the first stock on Enter", async () => {
    await open()
    table().focus()
    await user.keyboard("{Enter}")
    expect(details("AAA")).toBeVisible()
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
    await user.click(row("CCC"))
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
      "?rank=best_entry&sort=close&dir=asc&q=a&sector=Energy&group=volume&min=20&stock=BRK.B"
    )
    expect(search()).toHaveValue("a")
    expect(screen.getByRole("combobox", { name: "Sector" })).toHaveTextContent(
      "Energy"
    )
    expect(
      screen.getByRole("combobox", { name: "Signal group" })
    ).toHaveTextContent("Volume")
    expect(minimum()).toHaveValue(20)
    expect(screen.getByRole("radio", { name: "Best entry" })).toBeChecked()
    expect(tickers()).toEqual(["AAA"])
    // Its row is filtered out, but the link was to this stock.
    expect(details("BRK.B")).toBeVisible()
  })

  it("may hold nonsense", async () => {
    await open("?rank=x&sort=y&group=z&min=abc&stock=NOPE&view=other")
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
    const list = screen.getByRole("table", { name: "Excluded stocks" })
    const [, first, second] = within(list).getAllByRole("row")
    expect(first).toHaveTextContent(
      "XXXXenoEnergy4.00Price too low, No price data"
    )
    expect(second).toHaveTextContent("YYYYonderIndustrials–No price data")
    expect(within(list).queryByText("All groups")).toBeNull()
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
      "All groups: 60 of 100",
      "Best entry: 63 of 100",
      "change over 5 sessions: +8.3",
      "change over 5 sessions: -4.2",
    ]) {
      expect(ratings.getByRole("img", { name })).toBeVisible()
    }
    expect(ratings.getByText(/Timing only/)).toBeVisible()

    expect(
      panel
        .getAllByRole("region")
        .map((region) => region.getAttribute("aria-label"))
    ).toEqual([
      "Ratings",
      "Price chart",
      "Rating breakdown",
      "After similar past cases",
      "Indicator values",
    ])
    const breakdown = panel.getByRole("region", { name: "Rating breakdown" })
    expect(breakdown).toHaveTextContent(
      "All groups 59.7 = Trend 12.5 + Breakout 0 + Pullback 16.7 + Momentum 5.6 + Volume 16.7 + Relative strength 8.3"
    )
    expect(breakdown).toHaveTextContent(
      "Best entry 62.5 = Trend 18.8 + Entry 25 + Volume 12.5 + Relative strength 6.3"
    )
    expect(breakdown).toHaveTextContent(
      "Entry is the best of Breakout, Pullback, Momentum. Here Pullback counts."
    )
    expect(breakdown).toHaveTextContent("Pullback100")
    const signal = (name: string) =>
      within(breakdown).getByRole("button", { name }).closest("li")
    expect(signal("T1 Uptrend")).toHaveTextContent(/Uptrendactive$/)
    expect(signal("T2 Cross")).toHaveTextContent(/not active$/)
  })

  it("explain a rating on keyboard focus", async () => {
    await open("?stock=AAA")
    const ratings = within(screen.getByRole("region", { name: "Ratings" }))
    await user.tab()
    ratings.getByRole("button", { name: "Best entry" }).focus()
    expect(await screen.findByRole("tooltip")).toHaveTextContent("The best.")
  })

  it("show the indicator values by their kind", async () => {
    await open("?stock=AAA")
    const values = screen.getByRole("region", { name: "Indicator values" })
    expect(values).toHaveTextContent("20-day average1,201.46")
    expect(values).toHaveTextContent("On-balance volume270.7M")
    expect(values).toHaveTextContent("Swing low–")
    expect(values).toHaveTextContent("Cross above zeroyes")
  })

  it("say when an old scan has no parts", async () => {
    await open("?stock=BBB")
    expect(details("BBB")).toHaveTextContent(
      "The parts of All groups were not stored with this scan."
    )
  })

  it("close with the button and with Escape", async () => {
    await open("?stock=AAA")
    await user.click(screen.getByRole("button", { name: "Close the details" }))
    expect(screen.queryByRole("complementary")).toBeNull()
    await user.click(row("BBB"))
    await user.keyboard("{Escape}")
    expect(screen.queryByRole("complementary")).toBeNull()
    await expectAddress("")
  })
})

describe("the check of the ratings", () => {
  const marks = (area: HTMLElement) =>
    within(area).getAllByRole("link", { name: /by the backtest$/ })

  it("is beside the filters, for the rating ranked by", async () => {
    await open()
    const filters = screen.getByRole("region", { name: "Filters" })
    await within(filters).findByRole("link")
    const [mark] = marks(filters)
    expect(mark).toHaveTextContent("Not confirmed by the backtest")
    expect(mark).toHaveAttribute("href", "/backtest?show=ratings")
    act(() => {
      mark?.focus()
    })
    expect(await screen.findByRole("tooltip")).toHaveTextContent(
      "The check of all_groups, 20, all."
    )
    await rankBy("Best entry")
    act(() => {
      marks(filters)[0]?.blur()
      marks(filters)[0]?.focus()
    })
    expect(await screen.findByRole("tooltip")).toHaveTextContent(
      "The check of best_entry, 20, all."
    )
  })

  it("is below both ratings in the details, also when confirmed", async () => {
    const definition = { ...BACKTEST.definition, default_horizon: 5 }
    await open("?stock=AAA", STOCKS, META, ok({ ...BACKTEST, definition }))
    const ratings = screen.getByRole("region", { name: "Ratings" })
    await within(ratings).findAllByRole("link")
    expect(marks(ratings).map((mark) => mark.textContent)).toEqual([
      "Not confirmed by the backtest",
      "Confirmed by the backtest",
    ])
  })

  it("leads to the rating bands", async () => {
    await open()
    await user.click(
      await screen.findByRole("link", { name: /by the backtest$/ })
    )
    expect(
      await screen.findByRole("table", { name: "Rating bands of All groups" })
    ).toBeVisible()
  })

  it("is absent without a backtest", async () => {
    await open("?stock=AAA", STOCKS, META, httpError(404, "None."))
    await screen.findByText(/No backtest is stored yet/)
    expect(screen.queryByRole("link", { name: /by the backtest$/ })).toBeNull()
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
      "All groups 50 to under 60",
      "Best entry 60 to under 70",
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
    expect(cases()[3]).toEqual([
      "Best entry 70 to under 80",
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
    await user.click(row("BBB"))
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
    expect(
      await within(section()).findByText(
        "No backtest is stored yet. The next scan run stores one."
      )
    ).toBeVisible()
    cleanup()
    await open("?stock=AAA", STOCKS, META, httpError(500, "Broken."))
    expect(await within(section()).findByRole("alert")).toHaveTextContent(
      "The backtest could not be loaded. Broken."
    )
  })
})
