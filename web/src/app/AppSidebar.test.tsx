import { act, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { beforeEach, expect, it, vi } from "vitest"

import type { ScanStatus } from "@/api/types"
import { NONE_UNSEEN } from "@/test/fakeAlerts"
import { fakeApi, IDLE, ok, renderApp, SCAN } from "@/test/fakeApi"

import { SCANNER, SECTIONS } from "./sections"
import { ROOM_FOR_NAMES, SIDEBAR_KEY } from "./useSidebar"

const STATUS = "GET /api/scan/status"
const RUNNING: ScanStatus = {
  ...IDLE,
  state: "running",
  phase: "updating_prices",
  phase_name: "Updating prices",
}
const COUNTS = {
  "GET /api/alerts/count": ok({
    unseen: 3,
    by_level: { serious: 1, warning: 2, notice: 0, plan: 0 },
  }),
  "GET /api/learning/count": ok({ waiting: 2 }),
}
const COLLAPSE = "Collapse the navigation"
const EXPAND = "Expand the navigation"

const navigation = () => within(screen.getByRole("navigation"))
const link = (name: string | RegExp) => navigation().getByRole("link", { name })
const button = (name: string) => screen.getByRole("button", { name })
const title = () => screen.getByRole("heading", { level: 1 })

/** A window with or without room for the names. Returns how to change that. */
function fakeWindow(hasRoom: boolean) {
  const list = Object.assign(new EventTarget(), { matches: hasRoom })
  vi.stubGlobal("matchMedia", (query: string) =>
    query === ROOM_FOR_NAMES
      ? list
      : Object.assign(new EventTarget(), { matches: false })
  )
  return (matches: boolean) => {
    list.matches = matches
    list.dispatchEvent(new Event("change"))
  }
}

beforeEach(() => {
  window.localStorage.clear()
})

it.each([true, false])(
  "lists all sections in order, with room for names: %s",
  async (hasRoom) => {
    fakeWindow(hasRoom)
    fakeApi()
    renderApp("/backtest")
    await screen.findByText(SCAN.market.text)
    const links = navigation().getAllByRole("link")
    expect(links.map((entry) => entry.textContent)).toEqual([
      "Scanner",
      "Portfolio",
      "Alerts",
      "Backtest",
      "Track record",
      "Learning",
      "Chance model",
    ])
    expect(links.map((entry) => entry.getAttribute("href"))).toEqual(
      SECTIONS.map(({ path }) => path)
    )
    expect(link("Backtest")).toHaveAttribute("aria-current", "page")
    expect(
      links.filter((entry) => entry.hasAttribute("aria-current"))
    ).toHaveLength(1)
    expect(title()).toHaveTextContent("Stock scanner")
  }
)

it("marks the section that was opened", async () => {
  fakeApi()
  renderApp("/backtest")
  await userEvent.click(link("Learning"))
  expect(link("Learning")).toHaveAttribute("aria-current", "page")
  expect(link("Backtest")).not.toHaveAttribute("aria-current")
})

it.each([true, false])(
  "counts what waits for the user, with room for names: %s",
  async (hasRoom) => {
    fakeWindow(hasRoom)
    fakeApi(COUNTS)
    renderApp()
    const alerts = await navigation().findByRole("link", {
      name: /^Alerts ?3 ?not marked as seen, serious ones among them$/,
    })
    expect(within(alerts).getByTestId("warning-mark")).toBeInTheDocument()
    expect(
      await navigation().findByRole("link", {
        name: /^Learning ?2 ?waiting for your decision$/,
      })
    ).toBeVisible()
    expect(
      within(alerts).getByTitle(/^Not marked as seen\sSerious: 1\sWarning: 2$/)
    ).toBeVisible()
  }
)

it("collapses and expands, and keeps the focus on the button", async () => {
  fakeWindow(true)
  fakeApi()
  renderApp()
  expect(button(COLLAPSE)).toHaveAttribute("aria-expanded", "true")
  await userEvent.click(button(COLLAPSE))
  expect(button(EXPAND)).toHaveAttribute("aria-expanded", "false")
  expect(button(EXPAND)).toHaveFocus()
  expect(screen.queryByRole("button", { name: COLLAPSE })).toBeNull()
  expect(title()).toHaveTextContent("Stock scanner")
  await userEvent.keyboard("{Enter}")
  expect(button(COLLAPSE)).toHaveAttribute("aria-expanded", "true")
  expect(button(COLLAPSE)).toHaveFocus()
})

it("names a section beside its icon only when collapsed", async () => {
  fakeWindow(true)
  fakeApi()
  renderApp()
  await userEvent.hover(link("Backtest"))
  act(() => {
    link("Portfolio").focus()
  })
  expect(screen.queryByRole("tooltip")).toBeNull()
  await userEvent.click(button(COLLAPSE))
  act(() => {
    link("Backtest").focus()
  })
  expect(await screen.findByRole("tooltip")).toHaveTextContent("Backtest")
})

it("says about every section what it is for", async () => {
  fakeWindow(true)
  fakeApi()
  renderApp("/backtest")
  await screen.findByText(SCAN.market.text)
  for (const { name, description } of SECTIONS) {
    const about = button(`About ${name}`)
    expect(about.closest("a")).toBeNull()
    act(() => {
      about.focus()
    })
    expect(await screen.findByRole("tooltip")).toHaveTextContent(description)
    expect(about).toHaveAccessibleDescription(description)
  }
  expect(navigation().getAllByRole("button")).toHaveLength(SECTIONS.length)
})

it("shows on hover what a section is for, and a click does not open it", async () => {
  fakeWindow(true)
  fakeApi()
  renderApp("/backtest")
  await screen.findByText(SCAN.market.text)
  await userEvent.hover(button("About Scanner"))
  const { description } = SCANNER
  expect(await screen.findByRole("tooltip")).toHaveTextContent(description)
  await userEvent.click(button("About Scanner"))
  expect(screen.getByRole("tooltip")).toHaveTextContent(description)
  expect(link("Backtest")).toHaveAttribute("aria-current", "page")
  expect(link("Scanner")).not.toHaveAttribute("aria-current")
})

it("has the information of a section directly after its link", async () => {
  fakeWindow(true)
  fakeApi()
  renderApp("/backtest")
  await screen.findByText(SCAN.market.text)
  const stops = SECTIONS.flatMap(({ name }) => [
    link(name),
    button(`About ${name}`),
  ])
  for (const stop of [...stops, button(COLLAPSE)]) {
    await userEvent.tab()
    expect(stop).toHaveFocus()
  }
})

it("tells it in the tooltip of the name when collapsed", async () => {
  fakeWindow(false)
  fakeApi()
  renderApp("/backtest")
  await screen.findByText(SCAN.market.text)
  expect(navigation().queryByRole("button")).toBeNull()
  for (const { name, description } of SECTIONS) {
    act(() => {
      link(name).focus()
    })
    const tooltip = await screen.findByRole("tooltip")
    expect(within(tooltip).getByText(name)).toBeInTheDocument()
    expect(within(tooltip).getByText(description)).toBeInTheDocument()
    expect(link(name)).toHaveAccessibleName(name)
  }
})

it("comes before the controls of the header", async () => {
  fakeApi()
  renderApp("/backtest")
  await screen.findByText(SCAN.market.text)
  const stops = [
    ...navigation().getAllByRole("link"),
    button(EXPAND),
    within(screen.getByRole("banner")).getByRole("button", { name: /Market/ }),
  ]
  for (const stop of stops) {
    await userEvent.tab()
    expect(stop).toHaveFocus()
  }
})

it("remembers the choice, whatever the width of the window", async () => {
  fakeWindow(true)
  fakeApi()
  const { unmount } = renderApp()
  expect(window.localStorage.getItem(SIDEBAR_KEY)).toBeNull()
  await userEvent.click(button(COLLAPSE))
  expect(window.localStorage.getItem(SIDEBAR_KEY)).toBe("collapsed")
  unmount()

  const second = renderApp()
  await userEvent.click(button(EXPAND))
  expect(window.localStorage.getItem(SIDEBAR_KEY)).toBe("expanded")
  second.unmount()

  fakeWindow(false)
  renderApp()
  expect(button(COLLAPSE)).toBeVisible()
})

it.each([null, "wide"])(
  "follows the width of the window while the stored choice is %s",
  (stored) => {
    if (stored !== null) window.localStorage.setItem(SIDEBAR_KEY, stored)
    const resize = fakeWindow(true)
    fakeApi()
    renderApp()
    expect(button(COLLAPSE)).toBeVisible()
    act(() => {
      resize(false)
    })
    expect(button(EXPAND)).toBeVisible()
  }
)

it("works without the storage of the browser", async () => {
  fakeWindow(true)
  const refuse = () => {
    throw new DOMException("refused", "SecurityError")
  }
  vi.stubGlobal("localStorage", { getItem: refuse, setItem: refuse })
  fakeApi()
  renderApp()
  await userEvent.click(button(COLLAPSE))
  expect(button(EXPAND)).toBeVisible()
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
  const alerts = () => link(/^Alerts/)
  expect(alerts()).toHaveTextContent(/^Alerts$/)
  counts = {
    unseen: 3,
    by_level: { serious: 1, warning: 2, notice: 0, plan: 0 },
  }
  status = { ...IDLE, state: "succeeded", run_id: 2 }
  await waitFor(() => {
    expect(alerts()).toHaveTextContent(/^Alerts3 not marked as seen, serious/)
  })
  expect(within(alerts()).getByTestId("warning-mark")).toBeInTheDocument()
  expect(within(alerts()).getByTitle(/Serious: 1\sWarning: 2$/)).toBeVisible()
})
