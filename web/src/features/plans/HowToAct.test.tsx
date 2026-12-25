import { screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { useLocation, useNavigate } from "react-router"
import { beforeEach, describe, expect, it, vi } from "vitest"

import type { PlanLevel } from "@/api/types"
import { type Answer, fakeApi, httpError, ok, renderApp } from "@/test/fakeApi"
import { stockEndpoints } from "@/test/fakeExplanations"
import {
  fakePlan,
  fakePlans,
  fakeTestSummary,
  NO_PLAN,
  NOT_FITTING,
} from "@/test/fakePlans"
import { STOCKS } from "@/test/fakeStocks"

// Drawing has its own tests; here it matters which levels the chart is given.
vi.mock("@/features/scanner/chart/PriceChart", () => ({
  PriceChart: ({ planLevels = [] }: { planLevels?: PlanLevel[] }) => (
    <p data-testid="drawn">{planLevels.map(({ name }) => name).join(", ")}</p>
  ),
}))

const user = userEvent.setup()
const scrolled = vi.fn<(this: Element) => void>()

beforeEach(() => {
  vi.spyOn(Element.prototype, "clientHeight", "get").mockReturnValue(800)
  scrolled.mockClear()
  vi.spyOn(Element.prototype, "scrollIntoView").mockImplementation(function (
    this: Element
  ) {
    scrolled.call(this)
  })
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query.includes("min-width"),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }))
})

function Address() {
  const navigate = useNavigate()
  return (
    <>
      <output data-testid="address">{useLocation().search}</output>
      <button onClick={() => void navigate(-1)}>Back</button>
    </>
  )
}

async function open(search: string, plans: Answer = ok(fakePlans("AAA"))) {
  fakeApi({
    "GET /api/scan/latest": ok(STOCKS),
    ...stockEndpoints(STOCKS.rows),
    "GET /api/stocks/AAA/plans": plans,
  })
  renderApp(`/scanner${search}`, <Address />)
  await screen.findByRole("treegrid")
}

const section = () => screen.getByRole("region", { name: "How to act" })
const chosen = () =>
  within(section())
    .getAllByRole("radio")
    .find((radio) => radio.getAttribute("aria-checked") === "true")?.textContent
const cells = (name: string) =>
  within(within(section()).getByRole("table", { name }))
    .getAllByRole("row")
    .slice(1)
    .map((row) => [...row.children].map((cell) => cell.textContent))
const expectAddress = (expected: string) =>
  waitFor(() => {
    expect(screen.getByTestId("address").textContent).toBe(expected)
  })
const act = (ticker: string, strategy: string) =>
  screen.getAllByRole("button", {
    name: `How to act on ${ticker}: ${strategy}`,
  })

describe("the button", () => {
  it("opens the plan of its strategy in view, and back leads to the list", async () => {
    await open("?q=a")
    await user.click(
      screen.getByRole("button", { name: "All strategies of AAA" })
    )
    const [button] = act("AAA", "Medium-term")
    if (!button) throw new Error("There is no button.")
    await user.click(button)
    expect(chosen()).toBe("Medium-term")
    expect(scrolled.mock.contexts).toEqual([section()])
    // The row stays as it was.
    expect(
      screen.getByRole("button", { name: "All strategies of AAA" })
    ).toHaveAttribute("aria-expanded", "true")
    await expectAddress("?q=a&stock=AAA&plan=medium_term&open=AAA")

    await user.click(screen.getByRole("button", { name: "Back" }))
    await expectAddress("?q=a&open=AAA")
    expect(screen.queryByRole("complementary")).toBeNull()
  })

  it("works from the details, also a second time for the same plan", async () => {
    await open("?stock=AAA")
    expect(scrolled).not.toHaveBeenCalled()
    const [button] = act("AAA", "Long-term")
    if (!button) throw new Error("There is no button.")
    await user.click(button)
    expect(chosen()).toBe("Long-term")
    await user.click(button)
    expect(scrolled).toHaveBeenCalledTimes(2)
    await expectAddress("?stock=AAA&plan=long_term")
  })

  it("is undone by More of another stock", async () => {
    await open("?stock=AAA&plan=long_term")
    expect(scrolled).toHaveBeenCalledTimes(1)
    await user.click(screen.getByRole("button", { name: "More about CCC" }))
    expect(chosen()).toBe("Medium-term")
    expect(scrolled).toHaveBeenCalledTimes(1)
    await expectAddress("?stock=CCC")
  })
})

describe("the plan", () => {
  it("is first that of the best strategy, else the short-term one", async () => {
    await open("?stock=CCC")
    expect(chosen()).toBe("Medium-term")
    await user.click(screen.getByRole("button", { name: "More about BBB" }))
    expect(chosen()).toBe("Short-term")
  })

  it("shows the levels with their rules, and the test without a click", async () => {
    await open("?stock=AAA&plan=short_term")
    await within(section()).findByRole("table", { name: "Short-term plan" })
    expect(section()).toHaveTextContent(
      "Short-term plan: rating 80, the strategy fits."
    )
    expect(section()).not.toHaveTextContent("Only what the rules would say.")
    expect(section()).toHaveTextContent(
      "Made after the close of Mon, 21 Dec 2026, 100.00, for the next session."
    )
    expect(cells("Short-term plan")).toEqual([
      ["Buy limit", "102.00", "+2.0%"],
      ["The rule of the Buy limit."],
      ["Stop-loss", "94.00", "-6.0%"],
      ["The rule of the Stop-loss."],
      ["Sell level", "119.30", "+19.3%"],
      ["The rule of the Sell level."],
      ["Time limit", "10 sessions", ""],
      ["Then sell at the close."],
    ])
    expect(section()).toHaveTextContent(
      "Risk 6.0%, reward 19.3%, 3.2 times the risk, from the last close."
    )

    expect(
      within(section()).getByText(
        "The short_term plan returned less than holding on average, and its worst were milder."
      )
    ).toBeVisible()
    expect(cells("Test of the Short-term plan")).toEqual([
      ["Purchases", "96,963", "96,963"],
      ["With a gain", "47.2%", "47.2%"],
      ["Mean", "+0.10%", "+0.24%"],
      ["Median", "-0.50%", "-0.50%"],
      ["Worst 5%", "-8.1%", "-10.6%"],
      ["Worst trade", "-44.0%", "-44.0%"],
    ])
    expect(section()).toHaveTextContent(
      "Of the 96,964 trades that have ended: 13.8% at the sell level, 36.1% at the stop-loss, 50.0% at the time limit."
    )
    expect(section()).not.toHaveTextContent("fewer than 30 trades")
    expect(
      within(
        within(section()).getByRole("list", { name: "About these statistics" })
      )
        .getAllByRole("listitem")
        .map((note) => note.textContent)
    ).toEqual(["No advice and no forecast.", "Stocks move together."])
    expect(
      within(section()).getByRole("link", { name: "Full test" })
    ).toHaveAttribute("href", "/backtest?show=plans&strategy=short_term")
    // It is no rating: no chip in its colour.
    expect(within(section()).queryByRole("img")).toBeNull()
  })

  it("has a moving exit and no sell level in the long term", async () => {
    await open("?stock=AAA&plan=long_term")
    await within(section()).findByRole("table", { name: "Long-term plan" })
    expect(cells("Long-term plan").map(([name]) => name)).toEqual([
      "Buy limit",
      "The rule of the Buy limit.",
      "Exit level",
      "The rule of the Exit level.",
    ])
    expect(section()).toHaveTextContent("Risk 11.9%, from the last close.")
    expect(section()).toHaveTextContent(
      "100.0% after a close below the exit level"
    )
  })

  it("says plainly that the strategy does not fit", async () => {
    await open("?stock=AAA&plan=medium_term")
    await within(section()).findByRole("table", { name: "Medium-term plan" })
    // 59.87: as a whole number it would read as one that fits.
    expect(section()).toHaveTextContent(
      "Medium-term plan: rating 59.9, the strategy does not fit."
    )
    expect(section()).toHaveTextContent("Only what the rules would say.")
    expect(
      await within(section()).findByRole("link", { name: /by the backtest/ })
    ).toBeVisible()
  })

  it("says why there is none, and still shows the test", async () => {
    await open(
      "?stock=AAA&plan=long_term",
      ok(fakePlans("AAA", { plans: [fakePlan("long_term", NO_PLAN)] }))
    )
    expect(
      await within(section()).findByText(
        "No plan: the stock is not in a long-term uptrend."
      )
    ).toBeVisible()
    expect(
      within(section()).queryByRole("table", { name: "Long-term plan" })
    ).toBeNull()
    expect(section()).not.toHaveTextContent("Risk")
    expect(
      within(section()).getByRole("table", {
        name: "Test of the Long-term plan",
      })
    ).toBeVisible()
    expect(await screen.findByTestId("drawn")).toBeEmptyDOMElement()
  })

  it("warns of old prices and of too few trades", async () => {
    await open(
      "?stock=AAA&plan=short_term",
      ok(
        fakePlans("AAA", {
          old_prices: "These plans are out of date.",
          plans: [
            fakePlan("short_term", {
              test: fakeTestSummary("short_term", false),
            }),
          ],
        })
      )
    )
    expect(
      await within(section()).findByText("These plans are out of date.")
    ).toBeVisible()
    expect(within(section()).getByText("fewer than 30 trades")).toBeVisible()
  })

  it("says why there is no test", async () => {
    await open(
      "?stock=AAA&plan=medium_term",
      ok(
        fakePlans("AAA", {
          no_test: "No test is stored.",
          plans: [fakePlan("medium_term", { ...NOT_FITTING, test: null })],
        })
      )
    )
    expect(
      await within(section()).findByText("No test is stored.")
    ).toBeVisible()
    expect(
      within(section()).getByRole("table", { name: "Medium-term plan" })
    ).toBeVisible()
  })

  it("says why it could not be loaded", async () => {
    await open("?stock=AAA", httpError(500, "Broken."))
    expect(await within(section()).findByRole("alert")).toHaveTextContent(
      "The plans could not be loaded. Broken."
    )
  })
})

it("puts the levels of the chosen plan on the chart, unless switched off", async () => {
  await open("?stock=AAA&plan=short_term")
  const drawn = await screen.findByTestId("drawn")
  await waitFor(() => {
    expect(drawn).toHaveTextContent("Buy limit, Stop-loss, Sell level")
  })
  await user.click(within(section()).getByRole("radio", { name: "Long-term" }))
  expect(drawn).toHaveTextContent("Buy limit, Exit level")
  await expectAddress("?stock=AAA&plan=long_term")
  // A choice in the section itself does not scroll.
  expect(scrolled).toHaveBeenCalledTimes(1)

  const onChart = within(section()).getByRole("checkbox", {
    name: "Plan on the chart",
  })
  expect(onChart).toBeChecked()
  await user.click(onChart)
  expect(drawn).toBeEmptyDOMElement()
  await user.click(onChart)
  expect(drawn).toHaveTextContent("Buy limit, Exit level")
})
