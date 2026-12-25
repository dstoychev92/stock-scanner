import { act, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { useLocation } from "react-router"
import { beforeEach, describe, expect, it, vi } from "vitest"

import type { Explanation } from "@/api/types"
import {
  type Answer,
  fakeApi,
  httpError,
  IDLE,
  ok,
  renderApp,
} from "@/test/fakeApi"
import {
  BY_THE_MODEL,
  SAMPLE,
  stockEndpoints,
  written,
} from "@/test/fakeExplanations"
import { STOCKS } from "@/test/fakeStocks"

// The chart has its own tests.
vi.mock("./chart/PriceChart", () => ({ PriceChart: () => <p>the chart</p> }))

const user = userEvent.setup()

beforeEach(() => {
  // jsdom has no layout: without a height no row would be in view.
  vi.spyOn(Element.prototype, "clientHeight", "get").mockReturnValue(800)
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query.includes("min-width"),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }))
})

const OF_AAA = "GET /api/stocks/AAA/explanation"

function Address() {
  return <output data-testid="address">{useLocation().search}</output>
}

async function open(
  search: string,
  endpoints: Parameters<typeof fakeApi>[0] = {}
) {
  const fetchMock = fakeApi({
    "GET /api/scan/latest": ok(STOCKS),
    ...stockEndpoints(STOCKS.rows),
    ...endpoints,
  })
  renderApp(`/scanner${search}`, <Address />)
  await screen.findByRole("region", { name: "Filters" })
  return fetchMock
}

const section = (name = "Why this rating") =>
  screen.getByRole("region", { name })
const loaded = (text: string | RegExp) => within(section()).findByText(text)
const table = () => screen.getByRole("treegrid", { name: "Rated stocks" })
const tickers = () =>
  within(table())
    .getAllByRole("row")
    .slice(1)
    .map((row) => /^\d+(BRK\.B|[A-Z]{3})/.exec(row.textContent)?.[1])
const openWith = (explanation: Explanation) =>
  open("?stock=AAA", { [OF_AAA]: ok(written("AAA", explanation)) })

describe("an explanation by the AI model", () => {
  it("is asked for once, for the date of the scan", async () => {
    const fetchMock = await open("?stock=AAA")
    await loaded(BY_THE_MODEL.why_now)
    const asked = fetchMock.mock.calls
      .map(([request]) => new URL(request.url))
      .filter(({ pathname }) => pathname.endsWith("/explanation"))
    expect(asked.map(({ search }) => search)).toEqual(["?scan_date=2026-12-21"])
  })

  it("shows the ratings with the news adjustment", async () => {
    await open("?stock=AAA")
    await loaded(BY_THE_MODEL.why_now)
    const lines = within(section())
      .getAllByRole("listitem")
      .map((item) => item.textContent)
    expect(lines).toEqual([
      "Long-term: base 78, news -10, final68",
      "Medium-term: base 58, news -10, final48",
    ])
    expect(
      within(section()).getByRole("img", {
        name: "Long-term, final: 68 of 100",
      })
    ).toHaveStyle({ backgroundColor: "rgb(6, 200, 90)" })
    expect(section()).toHaveTextContent(
      "An offering would dilute the shares.Alpha wins an order Wire · 18 Dec 2026"
    )
    const link = within(section()).getByRole("link", {
      name: "Alpha wins an order",
    })
    expect(link).toHaveAttribute("href", "https://news.example/order")
    expect(link).toHaveAttribute("target", "_blank")
    expect(link).toHaveAttribute("rel", "noopener noreferrer")
  })

  it("shows the invalidation, the outlook beside its base rate, and the writer", async () => {
    await open("?stock=AAA")
    await loaded(BY_THE_MODEL.why_now)
    expect(section()).toHaveTextContent(
      "Invalidation level: 1,201.46 (20-day average)" +
        BY_THE_MODEL.invalidation.text
    )
    // The level is said once, not also below the ratings.
    expect(screen.getAllByText("Invalidation level")).toHaveLength(1)
    const outlook = section("Outlook")
    for (const text of [
      BY_THE_MODEL.outlook.sentence,
      BY_THE_MODEL.outlook.difference_from_base_rate,
    ]) {
      expect(within(outlook).getByText(text)).toBeVisible()
    }
    expect(outlook).toHaveTextContent(
      "Base rate: 54.3% of 300 cases, from days with Trend + Pullback."
    )
    expect(section()).toHaveTextContent(
      /Data: close of 21 Dec 2026 · Written by Claude Sonnet 5.6 on 23 Dec 2026, [\d:]+ \(your time\)/
    )
    // Once for both sections.
    expect(outlook).not.toHaveTextContent("Data: close of")
    expect(screen.queryByRole("button", { name: "CHECK" })).toBeNull()
    expect(screen.queryByText(/This text is from a check/)).toBeNull()
    expect(screen.queryByText(/Only a sample/)).toBeNull()
    act(() => {
      within(outlook).getByRole("button", { name: "Base rate" }).focus()
    })
    expect(await screen.findByRole("tooltip")).toHaveTextContent(
      "How it is measured."
    )
  })

  it("has its other texts beside the data they are about", async () => {
    await open("?stock=AAA")
    await loaded(BY_THE_MODEL.why_now)
    expect(section("Company quality")).toHaveTextContent(
      /figures availableExplanationSales grow faster/
    )
    const risks = screen.getByRole("heading", { name: "Risks" }).parentElement
    expect(risks?.parentElement).toHaveTextContent(
      "ExplanationRisksThe market is weak.The report is near."
    )
    expect(section("After similar past cases")).toHaveTextContent(
      /casesExplanationCases like this did slightly worse/
    )
    const news = section("News")
    expect(news).toHaveTextContent(
      /^NewsExplanationAn order was won, and an offering may follow./
    )
    const [first, second] = within(news).getAllByRole("listitem")
    expect(first).toHaveTextContent(
      "A large order was won.Alpha wins an order Wire · 18 Dec 2026"
    )
    expect(second).toHaveTextContent(
      "Shares may be offered.Talk of a share offering Paper · 19 Dec 2026" +
        "Alpha wins an order Wire · 18 Dec 2026"
    )
    // The rumour has no address, so there is nothing to open.
    const links = within(news).getAllByRole("link")
    expect(links.map((link) => link.textContent)).toEqual([
      "Alpha wins an order",
      "Alpha wins an order",
    ])
    for (const link of links) {
      expect(link).toHaveAttribute("target", "_blank")
      expect(link).toHaveAttribute("rel", "noopener noreferrer")
    }
  })

  it("may lack a base rate, an invalidation level and claims", async () => {
    await openWith({
      ...BY_THE_MODEL,
      outlook: {
        ...BY_THE_MODEL.outlook,
        base_rate: null,
        base_rate_text: "unknown.",
      },
      invalidation: { text: "No support.", sentence: null, level: null },
      news: { relevant: false, summary: "No relevant news.", claims: [] },
    })
    await loaded("No support.")
    expect(section("Outlook")).toHaveTextContent("Base rate: unknown.")
    expect(section()).not.toHaveTextContent("The setup fails")
    expect(section("News")).toHaveTextContent("No relevant news.")
    expect(within(section("News")).queryByRole("list")).toBeNull()
  })

  it("marks the final rating of a signs-only stock", async () => {
    await open("?stock=BRK.B", {
      "GET /api/stocks/BRK.B/explanation": ok(written("BRK.B", BY_THE_MODEL)),
    })
    await loaded(BY_THE_MODEL.why_now)
    expect(
      within(section()).getByRole("img", {
        name: "Long-term, final: 68 of 100, signs only",
      })
    ).toBeVisible()
  })
})

describe("a sample", () => {
  it("says so at the top and beside each of its texts", async () => {
    await open("?stock=CCC")
    await loaded(SAMPLE.why_now)
    expect(section()).toHaveTextContent(/^Only a sample\.Why this rating/)
    expect(within(section()).getAllByText("Only a sample.")).toHaveLength(1)
    expect(section()).toHaveTextContent(/Sample written by code on 23 Dec/)
    for (const name of ["Company quality", "After similar past cases", "News"])
      expect(section(name)).toHaveTextContent("Explanation. Only a sample.")
    expect(section("News")).toHaveTextContent("The news was not read.")
  })

  it("has no chips for an adjustment of 0", async () => {
    await open("?stock=CCC")
    await loaded(SAMPLE.why_now)
    expect(section()).toHaveTextContent(
      "News adjustment: The news changes nothing. It was not read."
    )
    expect(within(section()).queryByRole("img")).toBeNull()
  })
})

describe("without an explanation", () => {
  const isAlone = () => {
    for (const name of ["Company quality", "After similar past cases", "News"])
      expect(section(name)).not.toHaveTextContent("Explanation")
    expect(screen.queryByRole("heading", { name: "Risks" })).toBeNull()
  }

  it("tells why it failed and when", async () => {
    await open("?stock=BRK.B")
    expect(
      await loaded(/^It could not be written: declined. \(23 Dec 2026/)
    ).toBeVisible()
    isAlone()
  })

  it("tells why there is none", async () => {
    await open("?stock=BBB")
    expect(await loaded("Only the top.")).toBeVisible()
    isAlone()
  })

  it("keeps room for one that is loading", async () => {
    let answer: (value: Answer) => void = () => undefined
    const waiting = new Promise<Answer>((resolve) => (answer = resolve))
    await open("?stock=AAA", { [OF_AAA]: () => waiting })
    expect(section()).toHaveAttribute("aria-busy", "true")
    expect(section().className).toContain("min-h-63")
    isAlone()
    act(() => {
      answer(ok(written("AAA", BY_THE_MODEL)))
    })
    await loaded(BY_THE_MODEL.why_now)
    expect(section()).toHaveAttribute("aria-busy", "false")
    expect(section().className).not.toContain("min-h-")
  })

  it("tells when it cannot be loaded", async () => {
    await open("?stock=AAA", { [OF_AAA]: httpError(500, "Broken.") })
    expect(await within(section()).findByRole("alert")).toHaveTextContent(
      "The assessment could not be loaded. Broken."
    )
  })
})

describe("the invalidation level", () => {
  it("is among the reasons of every stock", async () => {
    await open("?stock=BRK.B")
    expect(section()).toHaveTextContent(
      "Invalidation level: 450.00 (Swing low)"
    )
    await user.click(screen.getByRole("button", { name: "More about BBB" }))
    expect(section()).toHaveTextContent(
      "Invalidation level: There is no level."
    )
    act(() => {
      within(section())
        .getByRole("button", { name: "Invalidation level" })
        .focus()
    })
    expect(await screen.findByRole("tooltip")).toHaveTextContent(
      "The nearest support."
    )
  })
})

describe("in the table", () => {
  it("has a tag, another one for a sample and none for a failure", async () => {
    await open("")
    const tags = within(table()).getAllByRole("button", {
      name: /^(AI|SAMPLE):/,
    })
    expect(tags).toHaveLength(2)
    const [real, sample] = tags
    expect(real).toHaveAccessibleName("AI: Explained")
    expect(real?.closest("tr")).toHaveTextContent(/^1AAA/)
    expect(sample).toHaveAccessibleName("SAMPLE: Sample explanation")
    expect(sample?.closest("tr")).toHaveTextContent(/^2CCC/)
    act(() => {
      sample?.focus()
    })
    expect(await screen.findByRole("tooltip")).toHaveTextContent(
      "Sample explanationBy code."
    )
  })

  it("can be filtered for, also in the address", async () => {
    await open("")
    const filter = screen.getByRole("button", { name: "Explained" })
    expect(filter).toHaveAttribute("aria-pressed", "false")
    await user.click(filter)
    expect(tickers()).toEqual(["AAA", "CCC"])
    await waitFor(() => {
      expect(screen.getByTestId("address")).toHaveTextContent("?explained=1")
    })
    await user.click(screen.getByRole("button", { name: "Clear filters" }))
    expect(tickers()).toHaveLength(4)
    expect(filter).toHaveAttribute("aria-pressed", "false")
  })

  it("starts filtered from the address", async () => {
    await open("?explained=1&q=copper")
    expect(tickers()).toEqual(["CCC"])
    expect(screen.getByRole("button", { name: "Explained" })).toHaveAttribute(
      "aria-pressed",
      "true"
    )
  })
})

it("appears when the run that writes it has ended", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  let status = {
    ...IDLE,
    state: "running",
    phase: "explaining",
    phase_name: "Writing explanations",
    run_id: 2,
  }
  let isWritten = false
  const before = {
    ...STOCKS,
    rows: STOCKS.rows.map((row) => ({ ...row, explanation: null })),
  }
  await open("?stock=AAA", {
    "GET /api/scan/status": () => ok(status),
    "GET /api/scan/latest": () => ok(isWritten ? STOCKS : before),
    [OF_AAA]: () =>
      ok(
        isWritten
          ? written("AAA", BY_THE_MODEL)
          : {
              ...written("AAA", SAMPLE),
              state: "none",
              message: "Not yet.",
              created_at: null,
              explanation: null,
            }
      ),
  })
  await loaded("Not yet.")
  await screen.findByText("Writing explanations")
  isWritten = true
  // The scan is the one that was stored before.
  status = {
    ...IDLE,
    state: "succeeded",
    run_id: 2,
    explanations: "Two were written.",
  } as typeof status
  expect(await loaded(BY_THE_MODEL.why_now)).toBeVisible()
  expect(
    await within(table()).findByRole("button", { name: "AI: Explained" })
  ).toBeVisible()
  expect(screen.getByText("Two were written.")).toBeVisible()
})
