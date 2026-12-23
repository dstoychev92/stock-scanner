import { screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, expect, it, vi } from "vitest"

import type { Scan, ScanStatus } from "@/api/types"
import {
  type Answer,
  apiDown,
  fakeApi,
  httpError,
  IDLE,
  META,
  ok,
  renderApp,
  SCAN,
} from "@/test/fakeApi"

const RUNNING: ScanStatus = {
  ...IDLE,
  state: "running",
  phase: "updating_prices",
}
const RUN = "POST /api/scan/run"
const STATUS = "GET /api/scan/status"
const LATEST = "GET /api/scan/latest"

const header = () => within(screen.getByRole("banner"))
const runButton = () => header().getByRole("button", { name: /scan/i })

afterEach(() => {
  vi.unstubAllGlobals()
})

it("says that the scan is loading", async () => {
  fakeApi({ [LATEST]: () => new Promise<Answer>(() => undefined) })
  renderApp()
  expect(await screen.findByText("Loading the latest scan")).toBeVisible()
  expect(header().queryByText("Market")).toBeNull()
})

it("shows the market conditions, the dates and the footer note", async () => {
  fakeApi()
  renderApp()
  const chip = await screen.findByRole("img", {
    name: "Market conditions: 56 of 100",
  })
  expect(chip).toHaveStyle({ backgroundColor: "hsl(67, 70%, 58%)" })
  expect(header().getByText(SCAN.market.text)).toBeVisible()
  expect(header().getByText("Mon, 21 Dec 2026")).toBeVisible()
  expect(header().getByText(/your time/)).toHaveTextContent(/Scanned .* 2026/)
  expect(await screen.findByText(META.disclaimer)).toBeVisible()
  expect(header().getAllByRole("link")).toHaveLength(1)
  expect(runButton()).toBeEnabled()
  expect(screen.queryByRole("alert")).toBeNull()
})

it("is one row in a wide window", async () => {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query.includes("min-width"),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }))
  fakeApi()
  renderApp()
  const text = await screen.findByText(SCAN.market.text)
  expect(text).toHaveAttribute("title", SCAN.market.text)
  const row = runButton().closest("header > div")
  expect(row).toContainElement(text)
  expect(row).toContainElement(screen.getByRole("navigation"))
  expect(row).toContainElement(header().getByText("Mon, 21 Dec 2026"))
})

it("opens the figures behind the market conditions with the keyboard", async () => {
  fakeApi()
  renderApp()
  const chip = await header().findByRole("button", { name: /Market/ })
  chip.focus()
  await userEvent.keyboard("{Enter}")
  const popover = within(await screen.findByRole("dialog"))
  expect(popover.getByText("Index trend").parentElement).toHaveTextContent("33")
  expect(popover.getByText("Breadth").parentElement).toHaveTextContent(
    "unknown"
  )
  expect(popover.getByText("Above average").parentElement).toHaveTextContent(
    "43%"
  )
  expect(popover.getByText("VIX").parentElement).toHaveTextContent("15.30")
  await userEvent.keyboard("{Escape}")
  expect(screen.queryByRole("dialog")).toBeNull()
})

it("offers a scan when none is stored", async () => {
  const fetchMock = fakeApi({
    [LATEST]: httpError(404, "No scan is stored yet."),
    [RUN]: ok(RUNNING),
  })
  renderApp()
  expect(await screen.findByText("No scan yet")).toBeVisible()
  const page = within(screen.getByRole("main"))
  await userEvent.click(page.getByRole("button", { name: "Run scan" }))
  expect(fetchMock.mock.calls.some(([{ method }]) => method === "POST")).toBe(
    true
  )
})

it("says when the server does not answer, and tries again", async () => {
  apiDown()
  renderApp()
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "The app's server does not answer"
  )
  fakeApi()
  await userEvent.click(screen.getByRole("button", { name: "Try again" }))
  expect(await screen.findByText(SCAN.market.text)).toBeVisible()
  expect(await screen.findByText(META.disclaimer)).toBeVisible()
})

it("shows the server's explanation of another error", async () => {
  fakeApi({ [LATEST]: httpError(500, "The disk is full.") })
  renderApp()
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "The scan could not be loaded" + "The disk is full."
  )
})

it("runs a scan, shows its progress and then the new scan", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  let status: ScanStatus = IDLE
  let scan: Scan = SCAN
  fakeApi({
    [LATEST]: () => ok(scan),
    [STATUS]: () => ok(status),
    [RUN]: () => {
      status = RUNNING
      return ok(status)
    },
  })
  const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
  renderApp()
  await screen.findByText(SCAN.market.text)
  await user.click(runButton())
  expect(await screen.findByText("Updating prices")).toBeVisible()
  expect(runButton()).toBeDisabled()

  status = { ...RUNNING, done: 250, total: 1504 }
  const bar = await screen.findByRole("progressbar", {
    name: "Updating prices: 250 of 1,504",
  })
  expect(bar).toHaveAttribute("value", "250")

  status = { ...RUNNING, phase: "scanning" }
  expect(await screen.findByText("Rating all stocks")).toBeVisible()

  scan = { ...SCAN, market: { ...SCAN.market, text: "A better market" } }
  status = {
    ...IDLE,
    state: "succeeded",
    run_id: 2,
    warning: "The price update failed.",
  }
  expect(await screen.findByText("A better market")).toBeVisible()
  expect(screen.queryByRole("progressbar")).toBeNull()
  expect(screen.getByText("The price update failed.")).toBeVisible()
  expect(runButton()).toBeEnabled()
})

it("picks up a run that was started earlier", async () => {
  fakeApi({ [STATUS]: ok({ ...RUNNING, phase: "scanning" }) })
  renderApp()
  expect(await screen.findByText("Rating all stocks")).toBeVisible()
  expect(runButton()).toBeDisabled()
})

it("shows why the last run failed", async () => {
  fakeApi({ [STATUS]: ok({ ...IDLE, state: "failed", error: "no prices" }) })
  renderApp()
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "The last scan failed: no prices"
  )
  expect(runButton()).toBeEnabled()
})

it("shows why a run could not start", async () => {
  fakeApi({ [RUN]: httpError(500, "Out of order.") })
  renderApp()
  await userEvent.click(
    await header().findByRole("button", { name: "Run scan" })
  )
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "The scan could not start. Out of order."
  )
})

it("switches to a run that another window started", async () => {
  let status: ScanStatus = IDLE
  fakeApi({
    [STATUS]: () => ok(status),
    [RUN]: () => {
      status = RUNNING
      return httpError(409, "A scan is already running.")
    },
  })
  renderApp()
  await screen.findByText(SCAN.market.text)
  await userEvent.click(runButton())
  expect(await screen.findByText("Updating prices")).toBeVisible()
  await waitFor(() => {
    expect(screen.queryByRole("alert")).toBeNull()
  })
})

it("has a message for an unknown page", async () => {
  fakeApi()
  renderApp("/nowhere")
  expect(await screen.findByText("There is no such page")).toBeVisible()
})
