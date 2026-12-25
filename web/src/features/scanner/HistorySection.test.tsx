import { screen, within } from "@testing-library/react"
import { expect, it } from "vitest"

import { TooltipProvider } from "@/components/ui/tooltip"
import type { StockHistory } from "@/api/types"
import {
  type Answer,
  fakeApi,
  httpError,
  META,
  ok,
  renderWithApi,
} from "@/test/fakeApi"
import {
  ENTRY,
  fakeHistory,
  FROM_A_CHECK,
  SAMPLE_OUTLOOK,
} from "@/test/fakeTrackRecord"

import { HistorySection } from "./HistorySection"

function show(answer: Answer) {
  fakeApi({ "GET /api/stocks/AAA/history": answer })
  renderWithApi(
    <TooltipProvider>
      <HistorySection ticker="AAA" meta={META} />
    </TooltipProvider>
  )
}

/** The section once it is loaded, and its entries. */
async function open(history: StockHistory) {
  show(ok(history))
  await screen.findAllByText(/top stock|tracked/)
  const section = screen.getByRole("region", { name: "History" })
  return [...section.querySelectorAll<HTMLElement>("section > ul > li")]
}

it("shows what was said and what happened then", async () => {
  const [entry] = await open(fakeHistory("AAA", [ENTRY]))
  expect(entry).toHaveTextContent("Mon, 14 Dec 2026top stock · close 44.02")
  expect(entry).toHaveTextContent("Long-term: base 67, news -10, final57")
  const chip = within(entry as HTMLElement).getByRole("img", {
    name: "Medium-term, final: 71 of 100",
  })
  expect(chip).toHaveStyle({ backgroundColor: "rgb(4, 5, 6)" })
  expect(entry).toHaveTextContent("Base rate: 54.3% of 1,300 cases")
  for (const text of [
    "After 5 sessions +2.10%, the outlook came true",
    "After 20 sessions not known yet, decided on Thu, 14 Jan 2027",
    "After 60 sessions will stay unknown, the prices end",
  ]) {
    expect(entry).toHaveTextContent(text)
  }
  expect(screen.queryByText("SAMPLE")).toBeNull()
})

it("names a retired rating as the API does", async () => {
  const name = "All groups (retired on 2026-12-25)"
  const [rating] = ENTRY.ratings
  if (!rating) throw new Error("no ratings")
  const [entry] = await open(
    fakeHistory("AAA", [
      { ...ENTRY, ratings: [{ ...rating, id: "all_groups", name }] },
    ])
  )
  expect(entry).toHaveTextContent(`${name}: base 67, news -10, final57`)
})

it("marks a sample, and leaves out an adjustment of zero", async () => {
  const [entry] = await open(
    fakeHistory("AAA", [{ ...ENTRY, adjustment: 0, outlook: SAMPLE_OUTLOOK }])
  )
  expect(
    within(entry as HTMLElement).getByRole("button", { name: "SAMPLE" })
  ).toBeVisible()
  expect(entry).not.toHaveTextContent("news")
})

it("marks what a check on demand logged, and nothing else", async () => {
  const [checked, scanned] = await open(
    fakeHistory("AAA", [{ ...ENTRY, id: 2, source: FROM_A_CHECK }, ENTRY])
  )
  expect(checked).toHaveTextContent("CHECK")
  expect(scanned).not.toHaveTextContent("CHECK")
})

it("shows entries without an outlook or a rating, and how many there are", async () => {
  const untold = { ...ENTRY, group: "tracked", outlook: null, adjustment: null }
  const entries = await open(
    fakeHistory(
      "AAA",
      [
        { ...untold, id: 3, no_outlook: "No explanation was written." },
        { ...untold, id: 2, ratings: [], not_rated: ["Price too low"] },
      ],
      12
    )
  )
  expect(entries[0]).toHaveTextContent("No explanation was written.")
  expect(entries[0]).toHaveTextContent("After 5 sessions +2.10%")
  expect(entries[0]).not.toHaveTextContent("the outlook")
  expect(entries[1]).toHaveTextContent("Not rated: Price too low")
  expect(within(entries[1] as HTMLElement).queryByRole("img")).toBeNull()
  expect(screen.getByText("The newest 2 of 12 entries.")).toBeVisible()
})

it("says when nothing is logged", async () => {
  show(ok(fakeHistory("AAA", [])))
  expect(
    await screen.findByText("Nothing is logged about this stock.")
  ).toBeVisible()
})

it("says why it could not be loaded", async () => {
  show(httpError(500, "The disk is full."))
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "The history could not be loaded. The disk is full."
  )
})
