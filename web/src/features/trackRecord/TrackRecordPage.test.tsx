import { act, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { useLocation } from "react-router"
import { describe, expect, it } from "vitest"

import type { LoggedOutlook, TrackRecord } from "@/api/types"
import {
  type Answer,
  fakeApi,
  httpError,
  IDLE,
  ok,
  renderApp,
} from "@/test/fakeApi"
import { STOCKS } from "@/test/fakeStocks"
import {
  fakeOutlooks,
  FROM_A_CHECK,
  NOTHING_SCORED,
  OUTLOOK,
  SAMPLE_OUTLOOK,
  SCORED,
} from "@/test/fakeTrackRecord"

const RECORD = "GET /api/track-record"
const OUTLOOKS = "GET /api/history/outlooks"
const user = userEvent.setup()

function Address() {
  const { pathname, search } = useLocation()
  return <output data-testid="address">{pathname + search}</output>
}

async function open(
  record: TrackRecord,
  search = "",
  outlooks: LoggedOutlook[] = [SAMPLE_OUTLOOK],
  total = outlooks.length
) {
  fakeApi({
    "GET /api/scan/latest": ok(STOCKS),
    [RECORD]: ok(record),
    [OUTLOOKS]: ok(fakeOutlooks(outlooks, total)),
  })
  renderApp(`/track-record${search}`, <Address />)
  await screen.findByRole("region", { name: "Status" })
}

const section = (name: string) => within(screen.getByRole("region", { name }))
const table = (name: string) => screen.getByRole("table", { name })
/** The cells of every row that has a name, the name first. */
const rows = (name: string) =>
  within(table(name))
    .getAllByRole("rowheader")
    .map((header) =>
      [...(header.parentElement?.children ?? [])].map(
        (cell) => cell.textContent
      )
    )
const expectAddress = (expected: string) =>
  waitFor(() => {
    expect(screen.getByTestId("address").textContent).toBe(expected)
  })

describe("without any scored outlook", () => {
  it("says in every section what is missing", async () => {
    await open(NOTHING_SCORED)
    for (const name of ["Comparison", "Calibration"]) {
      expect(
        section(name).getByText("No outlooks are logged yet.")
      ).toBeVisible()
    }
    expect(
      section("News adjustment").getByText("No adjustments are logged yet.")
    ).toBeVisible()
    expect(section("Base rate alone").getByText(/^Logged/)).toHaveTextContent(
      "Logged base rates: 66. The first result can appear after Tue, 29 Dec 2026."
    )
    // The counts and the list are the only tables, and there is nothing to choose.
    await screen.findByRole("table", { name: "Logged outlooks" })
    expect(screen.getAllByRole("table")).toHaveLength(2)
    expect(screen.queryByRole("region", { name: "What to show" })).toBeNull()
    expect(screen.queryByRole("alert")).toBeNull()
  })

  it("counts what is logged and waiting", async () => {
    await open(NOTHING_SCORED)
    expect(rows("Status")[0]).toEqual([
      "All horizons",
      ...["0", "0", "0", "0", "–"],
      ...["44", "0", "44", "0", "Tue, 29 Dec 2026"],
    ])
    expect(rows("Status").map(([name]) => name)).toEqual([
      "All horizons",
      "5 sessions",
      "20 sessions",
    ])
  })

  it("says when nothing is logged at all", async () => {
    await open(NOTHING_SCORED, "", [])
    expect(
      await section("Logged outlooks").findByText("No outlook is logged.")
    ).toBeVisible()
    expect(screen.queryByRole("table", { name: "Logged outlooks" })).toBeNull()
  })
})

describe("the figures", () => {
  it("stand side by side for the model and the base rate", async () => {
    await open(SCORED)
    expect(rows("Comparison")).toEqual([
      [
        "All horizons",
        ...["43", "55.0%", "65.0%", "0.243", ""],
        ...["43", "60.0%", "65.0%", "0.243", ""],
      ],
      [
        "5 sessions",
        ...["43", "55.0%", "65.0%", "0.243", ""],
        ...["43", "60.0%", "65.0%", "0.243", ""],
      ],
      ["20 sessions", ...["0", "–", "–", "–", ""], ...["0", "–", "–", "–", ""]],
    ])
    expect(rows("Calibration")[1]).toEqual([
      "60 to under 70%",
      ...["43", "55.0%", "", ""],
      ...["43", "60.0%", "", ""],
    ])
    expect(rows("Base rate alone")[0]).toEqual([
      "All horizons",
      ...["90", "52.0%", "65.0%", "0.243", ""],
    ])
    expect(screen.getByText("Logged late: 2.")).toBeVisible()
  })

  it("of few cases are shown with a mark", async () => {
    await open(SCORED, "?model=x%2Fb")
    const [first] = rows("Comparison")
    expect(first?.slice(1, 6)).toEqual([
      "3",
      "33.3%",
      "65.0%",
      "0.243",
      "too few",
    ])
    const [mark] = within(table("Comparison")).getAllByRole("button", {
      name: "too few",
    })
    act(() => {
      mark?.focus()
    })
    expect(await screen.findByRole("tooltip")).toHaveTextContent(
      "Fewer than 30 cases."
    )
  })

  it("are those of the chosen model, which is in the address", async () => {
    await open(SCORED)
    const choice = within(screen.getByRole("radiogroup", { name: "AI model" }))
    await user.click(choice.getByRole("radio", { name: "Model A" }))
    expect(rows("Comparison")[0]?.[1]).toBe("40")
    expect(rows("Calibration")[1]?.[2]).toBe("57.5%")
    // The base rate alone does not depend on a model.
    expect(rows("Base rate alone")[0]?.[1]).toBe("90")
    await expectAddress("/track-record?model=x%2Fa")
    await user.click(choice.getByRole("radio", { name: "All AI models" }))
    await expectAddress("/track-record")
  })

  it("have a calibration per horizon", async () => {
    await open(SCORED)
    const choice = within(
      screen.getByRole("radiogroup", { name: "Calibration over" })
    )
    await user.click(choice.getByRole("radio", { name: "20 sessions" }))
    expect(
      section("Calibration").getByText("No outlooks are logged yet.")
    ).toBeVisible()
    expect(section("Base rate alone").getByText(/^Logged/)).toBeVisible()
    expect(rows("Comparison")).toHaveLength(3)
    await expectAddress("/track-record?horizon=20")
  })

  it("need no choice of a model if there is only one", async () => {
    await open({ ...SCORED, models: SCORED.models.slice(0, 2) })
    expect(screen.queryByRole("radiogroup", { name: "AI model" })).toBeNull()
  })

  it("may have nonsense in the address", async () => {
    await open(SCORED, "?model=y&horizon=7")
    expect(rows("Comparison")[0]?.[1]).toBe("43")
    expect(screen.getByRole("radio", { name: "All horizons" })).toBeChecked()
    await expectAddress("/track-record")
  })
})

it("shows the share that came true against the stated band", async () => {
  await open(SCORED)
  const row = within(table("Base rate alone")).getAllByRole("row")
  expect(row).toHaveLength(4)
  const bar = table("Calibration: Base rate alone").querySelector("td > span")
  const [band, line] = [...(bar?.children ?? [])] as HTMLElement[]
  expect([band?.style.left, band?.style.width]).toEqual(["60%", "10%"])
  expect(line?.style.left).toBe("52%")
})

it("shows what followed the news adjustments", async () => {
  await open(SCORED)
  await waitFor(() => {
    expect(rows("News adjustment: rank correlations")).toEqual([
      ["All groups", "40", "+0.10", "+0.25", ""],
      ["Best entry", "40", "unknown", "-0.05", ""],
    ])
  })
  expect(rows("News adjustment")).toEqual([
    ["Below zero", "4", "-1.25%", "25.0%", "too few"],
    ["Above zero", "36", "+2.00%", "60.0%", ""],
  ])
  expect(screen.getByText(/^The adjustments helped if/)).toBeVisible()
})

describe("the logged outlooks", () => {
  const LIST: LoggedOutlook[] = [
    { ...SAMPLE_OUTLOOK, id: 6 },
    {
      ...OUTLOOK,
      id: 5,
      ticker: "BRK.B",
      state: "came_true",
      result: "came true",
      price_return: 0.021,
    },
    {
      ...OUTLOOK,
      id: 4,
      state: "not_true",
      result: "did not come true",
      price_return: -0.01,
      not_counted: { reason: "late", mark: "LOGGED LATE", text: "Too late." },
    },
    {
      ...OUTLOOK,
      id: 3,
      ticker: "GONE",
      state: "unavailable",
      result: "will stay unknown, the prices end",
    },
  ]
  const cells = async () => {
    const list = await screen.findByRole("table", { name: "Logged outlooks" })
    return within(list)
      .getAllByRole("row")
      .slice(1)
      .map((row) => [...row.children].map((cell) => cell.textContent))
  }

  it("have their state, and marks if they do not count", async () => {
    await open(NOTHING_SCORED, "", LIST, 120)
    const shown = await cells()
    expect(shown[0]?.slice(0, 7)).toEqual([
      "Mon, 21 Dec 2026",
      "AAA Alpha Works",
      "SAMPLE",
      "65% that the close 20 sessions later is above that day's close.",
      "54.3% of 1,300 cases",
      "Thu, 21 Jan 2027",
      "not known yet",
    ])
    expect(shown.map((row) => [row[2], row[6]])).toEqual([
      ["SAMPLE", "not known yet"],
      ["Model A", "came true, +2.10%"],
      ["Model ALOGGED LATE", "did not come true, -1.00%"],
      ["Model A", "will stay unknown, the prices end"],
    ])
    expect(screen.getByText("The newest 4 of 120 outlooks.")).toBeVisible()
  })

  it("are marked if they come from a check on demand", async () => {
    const items = [{ ...OUTLOOK, id: 2, source: FROM_A_CHECK }, OUTLOOK]
    await open(NOTHING_SCORED, "", items)
    expect((await cells()).map((row) => row[2])).toEqual([
      "Model ACHECK",
      "Model A",
    ])
  })

  it("lead to the stock if it is in the latest scan", async () => {
    await open(NOTHING_SCORED, "", LIST)
    await cells()
    const list = within(table("Logged outlooks"))
    expect(await list.findByRole("link", { name: "BRK.B" })).toBeVisible()
    expect(list.queryByRole("link", { name: "GONE" })).toBeNull()
    await user.click(list.getByRole("link", { name: "BRK.B" }))
    await expectAddress("/scanner?stock=BRK.B")
  })

  it("say why they could not be loaded", async () => {
    fakeApi({ [OUTLOOKS]: httpError(500, "The disk is full.") })
    renderApp("/track-record")
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The logged outlooks could not be loaded. The disk is full."
    )
  })
})

it("always shows the notes", async () => {
  for (const record of [NOTHING_SCORED, SCORED]) {
    await open(record)
    for (const note of record.notes) {
      expect(screen.getAllByText(note).at(-1)).toBeVisible()
    }
  }
})

it("is reached from the navigation", async () => {
  fakeApi()
  renderApp("/backtest", <Address />)
  await user.click(screen.getByRole("link", { name: "Track record" }))
  expect(await screen.findByRole("region", { name: "Status" })).toBeVisible()
  await expectAddress("/track-record")
})

it("is loaded again after a scan run, which fills in outcomes", async () => {
  let record = NOTHING_SCORED
  let status = IDLE
  fakeApi({
    [RECORD]: () => ok(record),
    "GET /api/scan/status": () => ok(status),
    "POST /api/scan/run": () => ok({ ...IDLE, state: "running" }),
  })
  renderApp("/track-record")
  await screen.findByRole("region", { name: "Status" })
  record = SCORED
  status = { ...IDLE, state: "succeeded", run_id: 2 }
  await user.click(screen.getByRole("button", { name: "Run scan" }))
  expect(await screen.findByRole("table", { name: "Comparison" })).toBeVisible()
})

it("says that it is loading, or why it could not be loaded", async () => {
  fakeApi({ [RECORD]: () => new Promise<Answer>(() => undefined) })
  const { unmount } = renderApp("/track-record")
  expect(await screen.findByText("Loading the track record")).toBeVisible()
  unmount()
  fakeApi({ [RECORD]: httpError(500, "The disk is full.") })
  renderApp("/track-record")
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "The track record could not be loadedThe disk is full."
  )
})
