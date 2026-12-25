import { act, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { useLocation } from "react-router"
import { describe, expect, it } from "vitest"

import type { ChanceModel } from "@/api/types"
import { fakeApi, httpError, ok, renderApp } from "@/test/fakeApi"
import { CHANCE_MODEL, CONFIRMED_MODEL, SCORED } from "@/test/fakeChance"

const user = userEvent.setup()

function Address() {
  return <output data-testid="address">{useLocation().search}</output>
}

async function open(search = "", model: ChanceModel = CHANCE_MODEL) {
  fakeApi({ "GET /api/chance": ok(model) })
  renderApp(`/chance${search}`, <Address />)
  await screen.findByRole("region", { name: "The model" })
}

const section = (name: string) => screen.getByRole("region", { name })
const cells = (name: string) =>
  within(screen.getByRole("table", { name }))
    .getAllByRole("row")
    .map((row) => [...row.children].map((cell) => cell.textContent))
const LATER_YEARS = "The check on later years"
const STATED = "Stated chance against what happened"
const BREAKOUTS = "Breakouts from a long low base"

describe("the page", () => {
  it("is in the navigation, after the track record", async () => {
    await open()
    expect(
      within(screen.getByRole("navigation"))
        .getAllByRole("link")
        .map((link) => link.textContent)
        .slice(-2)
    ).toEqual(["Track record", "Chance model"])
  })

  it("says what the model is and that nothing is confirmed", async () => {
    await open()
    const model = section("The model")
    expect(model).toHaveTextContent(CHANCE_MODEL.evidence)
    expect(model).toHaveTextContent("Time spans confirmednone")
    expect(model).toHaveTextContent(
      "On prices fromTue, 19 Dec 2017 to Mon, 21 Dec 2026"
    )
    expect(model).toHaveTextContent(CHANCE_MODEL.next_fit)
    expect(screen.getByText("Cases overlap a lot.")).toBeVisible()
  })

  it("shows the check of a time span with what it lacks", async () => {
    await open()
    const check = section(LATER_YEARS)
    expect(check).toHaveTextContent("Short, 5 sessions")
    expect(check).toHaveTextContent("Not confirmed: about Short.")
    expect(
      within(check)
        .getAllByRole("listitem")
        .map((item) => item.textContent)
    ).toEqual(["a smaller error", "a better ranking"])
    expect(cells(LATER_YEARS)).toEqual([
      [
        "Test year",
        "Cases",
        "Gains",
        "Error, chances",
        "Error, normal chance",
        "Skill",
        "Ranked right in a day",
        "Gains, highest 10%",
        "Gains, lowest 10%",
      ],
      year("2020", "229,981", "-0.32%"),
      year("2021", "248,615", "+0.10%"),
      year("All years", "478,596", "-0.11%"),
    ])
    act(() => {
      within(check).getByRole("button", { name: "Skill" }).focus()
    })
    expect(await screen.findByRole("tooltip")).toHaveTextContent(
      "Below zero is worse."
    )
  })

  it("compares the stated chances with what happened", async () => {
    await open()
    expect(cells(STATED).slice(1)).toEqual([
      ["50 to under 55%", "400", "53.1%", "60.0%", ""],
      ["55 to under 60%", "87", "56.2%", "52.0%", ""],
    ])
    const [band, share] = screen
      .getByRole("table", { name: STATED })
      .querySelectorAll("td [style]")
    expect(band).toHaveStyle({ left: "50%", width: "5%" })
    expect(share).toHaveStyle({ left: "60%" })
  })

  it("switches the time span, also in the address", async () => {
    await open("", CONFIRMED_MODEL)
    expect(section("The model")).toHaveTextContent("Time spans confirmedMedium")
    await user.click(screen.getByRole("radio", { name: "Medium" }))
    const check = section(LATER_YEARS)
    expect(check).toHaveTextContent("Confirmed: about Medium.")
    expect(check).not.toHaveTextContent("To be confirmed")
    expect(cells(BREAKOUTS).at(-1)).toContain("+20.12%")
    await waitFor(() => {
      expect(screen.getByTestId("address")).toHaveTextContent("?span=medium")
    })
  })

  it("reads the time span from the address", async () => {
    await open("?span=medium")
    expect(screen.getByRole("radio", { name: "Medium" })).toBeChecked()
  })

  it("ignores an unknown time span", async () => {
    await open("?span=nonsense")
    expect(screen.getByRole("radio", { name: "Short" })).toBeChecked()
  })

  it("shows the breakouts beside all stocks, and marks too few cases", async () => {
    await open()
    expect(section(BREAKOUTS)).toHaveTextContent("What counts as one.")
    expect(section(BREAKOUTS)).toHaveTextContent("Not a forecast.")
    expect(cells(BREAKOUTS)).toEqual([
      ["", "All rated stocks", "Breakout from a base"],
      ["Year", ...FOLLOWING, "", ...FOLLOWING, ""],
      ["2020", "6,000", "63.0%", "+1.05%", "", "0", "–", "–", ""],
      ["2021", ...FEW, ...FEW],
      ["All years", ...ALL_YEARS, "", ...ALL_YEARS, ""],
    ])
  })

  it("shows how the check came out at each fit", async () => {
    await open()
    const [, , fit] = cells("The check at each fit")
    expect(fit?.slice(1)).toEqual([
      "Not confirmed",
      "-0.11%",
      "49.7%",
      "Not confirmed",
      "–",
      "–",
    ])
  })
})

describe("the logged chances", () => {
  const logged = () => section("Logged chances")

  it("say when the first result can exist", async () => {
    await open()
    expect(cells("Logged chances: how many").at(-1)).toEqual([
      "Short, 5 sessions",
      "40",
      "0",
      "40",
      "0",
      "Tue, 29 Dec 2026",
    ])
    expect(logged()).toHaveTextContent(
      "No outcome is known yet. The first result can appear after the close of Tue, 29 Dec 2026."
    )
    expect(logged()).toHaveTextContent("Only the first logged one counts.")
    expect(within(logged()).getAllByRole("table")).toHaveLength(1)
  })

  it("are compared with the normal chance once scored", async () => {
    await open("", { ...CHANCE_MODEL, scoring: SCORED })
    expect(cells("Logged chances").at(-1)).toEqual([
      "Short, 5 sessions",
      "12",
      "50.0%",
      "53.0%",
      "0.251",
      "0.249",
      "66.7%",
      "33.3%",
      "too few cases",
    ])
    expect(cells("Logged chances: by stated chance").at(-1)).toEqual([
      "50 to under 60%",
      "12",
      "50.0%",
      "",
      "too few cases",
    ])
  })
})

describe("without a model", () => {
  it("says so", async () => {
    fakeApi({ "GET /api/chance": httpError(404, "Not estimated yet.") })
    renderApp("/chance")
    expect(await screen.findByText("No chance model to show")).toBeVisible()
    expect(screen.getByText("Not estimated yet.")).toBeVisible()
  })

  it("says that it is loading, and why it failed", async () => {
    fakeApi({ "GET /api/chance": httpError(500, "Broken.") })
    renderApp("/chance")
    expect(screen.getByText("Loading the chance model")).toBeVisible()
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The chance model could not be loadedBroken."
    )
  })
})

const FOLLOWING = ["Cases", "Gains", "Mean return"]
const FEW = ["20", "55.0%", "+0.35%", "too few cases"]
const ALL_YEARS = ["7,000", "48.8%", "+5.12%"]

/** A row of the check; its other figures are the same in every year. */
function year(name: string, cases: string, skill: string) {
  return [
    name,
    cases,
    "52.6%",
    "0.24979",
    "0.24951",
    skill,
    "49.7%",
    "53.0%",
    "52.0%",
  ]
}
