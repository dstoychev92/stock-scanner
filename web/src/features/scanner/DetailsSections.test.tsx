/** The sections at the top of the details, the "More" buttons and the excluded stocks. */

import { act, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { useLocation } from "react-router"
import { beforeEach, describe, expect, it, vi } from "vitest"

import type { Check, ExplanationAnswer, Scan } from "@/api/types"
import {
  type Answer,
  fakeApi,
  fakeNews,
  httpError,
  ok,
  renderApp,
} from "@/test/fakeApi"
import { CHECK, UNRATED } from "@/test/fakeChecks"
import { PROFILE, WITH_GAPS } from "@/test/fakeCompany"
import {
  BY_THE_MODEL,
  dataEndpoints,
  SAMPLE,
  stockEndpoints,
  written,
} from "@/test/fakeExplanations"
import { STOCKS } from "@/test/fakeStocks"
import { FROM_A_CHECK } from "@/test/fakeTrackRecord"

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

function Address() {
  const { pathname, search } = useLocation()
  return <output data-testid="address">{pathname + search}</output>
}
const address = () => screen.getByTestId("address").textContent

async function open(
  search: string,
  endpoints: Parameters<typeof fakeApi>[0] = {}
) {
  const fetchMock = fakeApi({
    "GET /api/scan/latest": ok(STOCKS),
    ...stockEndpoints(STOCKS.rows),
    ...dataEndpoints("XXX"),
    ...dataEndpoints("YYY"),
    ...endpoints,
  })
  renderApp(`/scanner${search}`, <Address />)
  await screen.findByRole("region", { name: "Filters" })
  return {
    posted: () =>
      fetchMock.mock.calls
        .map(([request]) => request)
        .filter(({ method }) => method === "POST")
        .map(({ url }) => new URL(url).pathname),
  }
}

const section = (name: string) => screen.getByRole("region", { name })
const why = () => section("Why this rating")
const outlook = () => section("Outlook")
const company = () => section("Company")
const panel = (ticker: string) =>
  screen.getByRole("complementary", { name: `Details of ${ticker}` })
const table = (name: string) => screen.getByRole("grid", { name })
const more = (ticker: string) =>
  screen.getByRole("button", { name: `More about ${ticker}` })

/** The answer about BBB once a check has written about it, later than the scan. */
const FROM_CHECK: ExplanationAnswer = {
  ...written("BBB", BY_THE_MODEL),
  source: FROM_A_CHECK,
  as_of: "2026-12-23",
}
const NONE: ExplanationAnswer = {
  ...FROM_CHECK,
  state: "none",
  message: "Only the top.",
  source: null,
  as_of: null,
  created_at: null,
  explanation: null,
}
const FAILED: ExplanationAnswer = {
  ...NONE,
  state: "failed",
  message: "It could not be written: declined.",
  created_at: "2026-12-23T14:50:00Z",
}
const OF_BBB = "GET /api/stocks/BBB/explanation"
const CHECK_BBB = "POST /api/stocks/BBB/check"

describe("the company", () => {
  const show = async (answer: Answer) => {
    await open("?stock=AAA", { "GET /api/stocks/AAA/company": answer })
    await waitFor(() => {
      expect(company()).toHaveAttribute("aria-busy", "false")
    })
    return within(company())
  }
  const facts = () =>
    within(company())
      .getAllByRole("term")
      .map((term) => (term.parentElement?.textContent ?? "").trim())

  it("has a summary, facts, a link and the source", async () => {
    const shown = await show(ok(PROFILE))
    expect(shown.getByText(PROFILE.summary ?? "")).toBeVisible()
    expect(facts()).toEqual([
      "SectorEnergy",
      "IndustryOil equipment",
      "Size by market valueVery large company, 3.4 trillion USD",
      "CountryUnited States",
      "Employees12,345",
      "Websitewww.alpha.example",
    ])
    const link = shown.getByRole("link")
    expect(link).toHaveAttribute("href", "https://www.alpha.example/")
    expect(link).toHaveAttribute("target", "_blank")
    expect(link).toHaveAttribute("rel", "noreferrer")
    expect(company()).toHaveTextContent(
      /From the profile at a provider\. Downloaded 20 Dec 2026, [\d:]+\.$/
    )
  })

  it("says what is missing", async () => {
    const shown = await show(ok(WITH_GAPS))
    expect(shown.getByText("The profile has no description.")).toBeVisible()
    expect(facts()).toContain("Size by market valueNot known")
    expect(facts()).toContain("EmployeesNot known")
    expect(shown.queryByRole("link")).toBeNull()
  })

  it("says when nothing is stored, without keeping room for it", async () => {
    await open("?stock=AAA")
    expect(
      await within(company()).findByText("No description is stored yet.")
    ).toBeVisible()
    expect(within(company()).queryByRole("term")).toBeNull()
    expect(company()).not.toHaveTextContent("Downloaded")
    expect(company().className).not.toContain("min-h-")
  })

  it("keeps room while it loads, and says when it cannot be loaded", async () => {
    const run = held()
    await open("?stock=AAA", { "GET /api/stocks/AAA/company": run.endpoint })
    expect(company()).toHaveAttribute("aria-busy", "true")
    expect(company().className).toContain("min-h-48")
    await run.answer(httpError(500, "Broken."))
    expect(await within(company()).findByRole("alert")).toHaveTextContent(
      "The company profile could not be loaded. Broken."
    )
  })
})

it("a text of a check has its mark, its dates and a link to the check", async () => {
  await open("?stock=BBB", { [OF_BBB]: ok(FROM_CHECK) })
  await within(why()).findByText(BY_THE_MODEL.why_now)
  expect(why()).toHaveTextContent("Data: close of 23 Dec 2026 · Written by")
  expect(within(why()).getByRole("button", { name: "CHECK" })).toBeVisible()
  expect(outlook()).not.toHaveTextContent("Data: close of")
  expect(within(outlook()).queryByRole("button", { name: "CHECK" })).toBeNull()
  expect(why()).toHaveTextContent(
    "This text is from a check as of 23 Dec 2026; the figures below are from the scan of 21 Dec 2026."
  )
  expect(
    within(why()).getByRole("link", { name: "Open the check" })
  ).toHaveAttribute("href", "/check/BBB")
  // Two dates, two levels: that of the text, and below the ratings that of the scan.
  expect(why()).toHaveTextContent(BY_THE_MODEL.invalidation.sentence ?? "")
  expect(section("Ratings")).toHaveTextContent(
    "Invalidation level: There is no level."
  )
})

describe("a stock without a text", () => {
  const button = () =>
    within(why()).getByRole("button", { name: "Write assessment" })

  /** Opens BBB, about which a check writes when it is told to. */
  async function openUnwritten(after: ExplanationAnswer = FROM_CHECK) {
    const run = held()
    const state = { answer: NONE, scan: STOCKS }
    const page = await open("?stock=BBB", {
      "GET /api/scan/latest": () => ok(state.scan),
      [OF_BBB]: () => ok(state.answer),
      [CHECK_BBB]: run.endpoint,
    })
    await within(why()).findByText("Only the top.")
    return {
      ...page,
      finish: (answer: Answer) => {
        state.answer = after
        state.scan = marked(after)
        return run.answer(answer)
      },
    }
  }

  it("says so in both sections and writes nothing by itself", async () => {
    const { posted } = await openUnwritten()
    expect(outlook()).toHaveTextContent(
      "There is no outlook without a written assessment."
    )
    expect(why()).toHaveTextContent("Invalidation level: There is no level.")
    expect(button()).toBeEnabled()
    expect(posted()).toEqual([])
  })

  it("gets one with the button, and the page stays", async () => {
    const { posted, finish } = await openUnwritten()
    await user.click(button())
    expect(within(why()).getByRole("status")).toHaveTextContent(
      /^Checking BBB: downloading prices and news/
    )
    expect(outlook()).toHaveTextContent("written in the same step")
    expect(why()).toHaveAttribute("aria-busy", "true")
    expect(outlook()).toHaveAttribute("aria-busy", "true")
    for (const other of screen.getAllByRole("button", { name: "Check stock" }))
      expect(other).toBeDisabled()

    await finish(ok({ ...CHECK, ticker: "BBB" }))
    expect(await within(why()).findByText(BY_THE_MODEL.why_now)).toBeVisible()
    expect(outlook()).toHaveTextContent(BY_THE_MODEL.outlook.sentence)
    const row = more("BBB").closest("tr")
    if (!row) throw new Error("no row")
    expect(
      await within(row).findByRole("button", { name: "AI: Explained" })
    ).toBeVisible()
    expect(posted()).toEqual(["/api/stocks/BBB/check"])
    expect(address()).toBe("/scanner?stock=BBB")
    expect(panel("BBB")).toBeVisible()
  })

  it("cannot be asked for while another stock is checked", async () => {
    const { finish } = await openUnwritten()
    await user.click(button())
    await user.click(more("BRK.B"))
    await within(why()).findByText(/It could not be written/)
    expect(button()).toBeDisabled()
    expect(within(why()).queryByRole("status")).toBeNull()
    await finish(ok({ ...CHECK, ticker: "BBB" }))
    await waitFor(() => {
      expect(button()).toBeEnabled()
    })
  })

  it.each<[string, Check, string]>([
    [
      "not written",
      { ...CHECK, state: "not_written", message: "Limit.", written: null },
      "Limit. Open the check",
    ],
    [
      "failed",
      { ...CHECK, state: "failed", message: "Declined.", written: null },
      "Declined. Open the check",
    ],
    [
      "unrated",
      UNRATED,
      `Not rated: Price too low${UNRATED.message} Open the check`,
    ],
  ])("says why a check ended without one: %s", async (_, check, text) => {
    const { finish } = await openUnwritten(
      check.state === "failed" ? FAILED : NONE
    )
    await user.click(button())
    await finish(ok({ ...check, ticker: "BBB" }))
    expect(await within(why()).findByRole("alert")).toHaveTextContent(text)
    expect(why()).not.toHaveTextContent("Only the top.")
    expect(why()).not.toHaveTextContent("It could not be written")
    expect(button()).toBeEnabled()
    expect(address()).toBe("/scanner?stock=BBB")
  })

  it("says why a check was refused, and can be tried again", async () => {
    const { posted, finish } = await openUnwritten(NONE)
    await user.click(button())
    await finish(httpError(409, "A scan is running."))
    expect(await within(why()).findByRole("alert")).toHaveTextContent(
      "A scan is running."
    )
    await user.click(button())
    expect(posted()).toHaveLength(2)
  })

  it("shows a stored failure with its time and the button", async () => {
    await open("?stock=BBB", { [OF_BBB]: ok(FAILED) })
    expect(
      await within(why()).findByText(/declined\. \(23 Dec 2026, /)
    ).toBeVisible()
    expect(button()).toBeEnabled()
  })

  it("has no button if a check could not write one", async () => {
    await open("?stock=BBB", {
      [OF_BBB]: ok({ ...NONE, message: "Switched off.", can_write: false }),
    })
    await within(why()).findByText("Switched off.")
    expect(
      screen.queryByRole("button", { name: "Write assessment" })
    ).toBeNull()
  })
})

describe("the More button", () => {
  it("opens the details of a rated stock, one at a time", async () => {
    await open("")
    expect(more("AAA")).toHaveAttribute("aria-expanded", "false")
    // With nothing selected every button can be reached with the keyboard.
    expect(more("CCC").tabIndex).toBe(0)
    more("CCC").focus()
    await user.keyboard("{Enter}")
    expect(panel("CCC")).toBeVisible()
    expect(more("CCC")).toHaveAttribute("aria-expanded", "true")
    // Now the next tab stops are those of the row and of the details.
    expect(more("AAA").tabIndex).toBe(-1)
    expect(more("CCC").tabIndex).toBe(0)

    await user.click(more("AAA"))
    expect(screen.getAllByRole("complementary")).toHaveLength(1)
    expect(panel("AAA")).toBeVisible()
    expect(more("CCC")).toHaveAttribute("aria-expanded", "false")
    await waitFor(() => {
      expect(address()).toBe("/scanner?stock=AAA")
    })
  })
})

describe("an excluded stock", () => {
  it("opens with its row, its button and the arrow keys", async () => {
    await open("?view=excluded")
    const list = table("Excluded stocks")
    await user.click(more("XXX"))
    expect(panel("XXX")).toBeVisible()
    expect(more("XXX")).toHaveAttribute("aria-expanded", "true")
    await waitFor(() => {
      expect(address()).toBe("/scanner?view=excluded&stock=XXX")
    })
    await user.click(within(list).getByText("Yonder"))
    expect(panel("YYY")).toBeVisible()
    list.focus()
    await user.keyboard("{ArrowUp}")
    expect(panel("XXX")).toBeVisible()
    await user.keyboard("{Escape}")
    expect(screen.queryByRole("complementary")).toBeNull()
    expect(list).toHaveFocus()
  })

  it("shows from the address why it is excluded, and no ratings", async () => {
    await open("?view=excluded&stock=XXX", {
      "GET /api/stocks/XXX/news": ok(fakeNews("XXX", 1)),
    })
    const details = within(panel("XXX"))
    expect(await details.findByText("Headline 1")).toBeVisible()
    expect(
      details
        .getAllByRole("region")
        .map((region) => region.getAttribute("aria-label"))
    ).toEqual([
      "Company",
      "Why it is excluded",
      "Price chart",
      "News",
      "History",
    ])
    expect(section("Why it is excluded")).toHaveTextContent(
      "No price dataPrice too lowThe scan gives an excluded stock no rating"
    )
    expect(details.getByRole("heading", { name: /^XXX\s*Xeno$/ })).toBeVisible()
    expect(details.getByRole("button", { name: "Check stock" })).toBeEnabled()
    expect(
      details.queryByRole("button", { name: "Write assessment" })
    ).toBeNull()
  })

  it("is not shown beside the rated stocks", async () => {
    await open("?stock=XXX")
    expect(screen.getByRole("treegrid", { name: "Rated stocks" })).toBeVisible()
    expect(screen.queryByRole("complementary")).toBeNull()
  })
})

it("a sample has one notice at the top", async () => {
  await open("?stock=CCC")
  await within(why()).findByText(SAMPLE.why_now)
  expect(why()).toHaveTextContent(/^Only a sample\.Why this rating/)
  expect(outlook()).not.toHaveTextContent("Only a sample.")
})

/** The scan after something was written, or failed, about BBB. */
function marked({ state }: ExplanationAnswer): Scan {
  if (state === "none") return STOCKS
  const explanation = {
    state,
    is_sample: false,
    points: state === "written" ? -10 : null,
  }
  return {
    ...STOCKS,
    rows: STOCKS.rows.map((row) =>
      row.ticker === "BBB" ? { ...row, explanation } : row
    ),
  }
}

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
