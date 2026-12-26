import { act, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, expect, it, vi } from "vitest"

import type { CompanyStatus, Scan, ScanStatus } from "@/api/types"
import { NONE_UNSEEN } from "@/test/fakeAlerts"
import {
  type Answer,
  apiDown,
  COMPANY_STATUS,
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
  phase_name: "Updating prices",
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
  expect(header().getByTitle("In your time zone")).toHaveTextContent(
    /Scanned .* 2026.*\(your time\)/
  )
  expect(await screen.findByText(META.disclaimer)).toBeVisible()
  expect(
    header()
      .getAllByRole("link")
      .map((link) => link.textContent)
  ).toEqual([
    "Scanner",
    "Portfolio",
    "Alerts",
    "Backtest",
    "Track record",
    "Learning",
    "Chance model",
  ])
  expect(runButton()).toBeEnabled()
  expect(screen.queryByRole("alert")).toBeNull()
})

it("has everything in one row", async () => {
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
  expect(await screen.findByText("No scan to show")).toBeVisible()
  // The API knows whether there is none or only one that is too old.
  expect(screen.getByText("No scan is stored yet.")).toBeVisible()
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

  status = { ...RUNNING, phase: "scanning", phase_name: "Rating all stocks" }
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

it("loads the scan when it is stored, and again after the company figures", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  let status: ScanStatus = { ...RUNNING }
  let scan: Scan = SCAN
  const company: CompanyStatus = {
    ...COMPANY_STATUS,
    notice: "Figures are due.",
  }
  let answerAgain = () => {}
  const newCompany = new Promise<void>((resolve) => (answerAgain = resolve))
  const named = (text: string) => ({
    ...SCAN,
    market: { ...SCAN.market, text },
  })
  fakeApi({
    [LATEST]: () => ok(scan),
    [STATUS]: () => ok(status),
    "GET /api/company/status": async () => {
      if (status.state === "running") return ok(company)
      await newCompany
      return ok(COMPANY_STATUS)
    },
  })
  renderApp()
  await screen.findByText(SCAN.market.text)
  // What a scan would do is of no interest while one runs.
  expect(screen.queryByText("Figures are due.")).toBeNull()

  scan = named("The first scan")
  status = {
    ...RUNNING,
    phase: "refreshing_figures",
    phase_name: "Downloading company figures",
    run_id: 1,
    done: 25,
    total: 1502,
  }
  expect(await screen.findByText("The first scan")).toBeVisible()
  expect(
    screen.getByRole("progressbar", {
      name: "Downloading company figures: 25 of 1,502",
    })
  ).toBeVisible()

  scan = named("The second scan")
  status = { ...IDLE, state: "succeeded", run_id: 2 }
  expect(await screen.findByText("The second scan")).toBeVisible()
  // The answer from before the run is out of date, also until the new one arrives.
  expect(screen.queryByText("Figures are due.")).toBeNull()
  act(answerAgain)
  await waitFor(() => {
    expect(screen.queryByText("Figures are due.")).toBeNull()
  })
})

it("counts the alerts again after a run", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  let status: ScanStatus = RUNNING
  let counts = NONE_UNSEEN
  fakeApi({
    [STATUS]: () => ok(status),
    "GET /api/alerts/count": () => ok(counts),
  })
  renderApp()
  await screen.findByText("Updating prices")
  const link = () => header().getByRole("link", { name: /^Alerts/ })
  expect(link()).toHaveTextContent(/^Alerts$/)
  counts = {
    unseen: 3,
    by_level: { serious: 1, warning: 2, notice: 0, plan: 0 },
  }
  status = { ...IDLE, state: "succeeded", run_id: 2 }
  await waitFor(() => {
    expect(link()).toHaveTextContent(/^Alerts3 not marked as seen, serious/)
  })
  expect(within(link()).getByTestId("warning-mark")).toBeInTheDocument()
  expect(within(link()).getByTitle(/Serious: 1\sWarning: 2$/)).toBeVisible()
})

it("tells what a scan will do about missing company figures", async () => {
  fakeApi({
    "GET /api/company/status": ok({
      ...COMPANY_STATUS,
      notice: "Figures are due.",
    }),
  })
  renderApp()
  expect(await screen.findByText("Figures are due.")).toBeVisible()
  expect(screen.queryByRole("alert")).toBeNull()
})

it("tells what the last run could not download", async () => {
  fakeApi({
    [STATUS]: ok({
      ...IDLE,
      state: "succeeded",
      run_id: 2,
      warning: "Old prices.",
      notices: ["No calendar.", "Stopped early."],
    }),
    "GET /api/company/status": ok({
      ...COMPANY_STATUS,
      notice: "Figures are due.",
    }),
  })
  renderApp()
  for (const text of ["Old prices.", "No calendar.", "Stopped early."]) {
    expect(await screen.findByText(text)).toBeVisible()
  }
  // The run itself said why.
  expect(screen.queryByText("Figures are due.")).toBeNull()
})

it("picks up a run that was started earlier", async () => {
  fakeApi({
    [STATUS]: ok({
      ...RUNNING,
      phase: "scanning",
      phase_name: "Rating all stocks",
    }),
  })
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
