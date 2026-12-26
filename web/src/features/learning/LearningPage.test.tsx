import { screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { expect, it } from "vitest"

import type { Learning } from "@/api/types"
import { type Answer, fakeApi, httpError, ok, renderApp } from "@/test/fakeApi"
import {
  FEW_LESSON,
  FEW_WEIGHT,
  LESSON,
  LESSON_IN_USE,
  NO_REVIEW,
  SAMPLE_LESSON,
  WEIGHT,
  WEIGHT_APPROVED,
  WITH_PROPOSALS,
} from "@/test/fakeLearning"

const user = userEvent.setup()
const ALL = "GET /api/learning"
const COUNT = "GET /api/learning/count"
const REVIEW = "POST /api/learning/review"
const APPROVE = "POST /api/learning/proposals/1/approve"
const REJECT = "POST /api/learning/proposals/1/reject"

/** The page on a server with this state, which a request can change. */
async function open(
  learning: Learning,
  endpoints: Parameters<typeof fakeApi>[0] = {}
) {
  const fetchMock = fakeApi({
    [ALL]: ok(learning),
    [COUNT]: ok({ waiting: learning.waiting }),
    ...endpoints,
  })
  const shown = renderApp("/learning")
  await screen.findByRole("region", { name: "Learning from results" })
  const sent = () =>
    fetchMock.mock.calls
      .filter(([{ method }]) => method !== "GET")
      .map(([{ method, url }]) => `${method} ${new URL(url).pathname}`)
  return { sent, fetchMock, ...shown }
}

const section = (name: string) => within(screen.getByRole("region", { name }))
const button = (name: string | RegExp) => screen.getByRole("button", { name })
const navigation = () =>
  within(screen.getByRole("navigation")).getByRole("link", {
    name: /^Learning/,
  })
const decision = () => screen.getByLabelText("Your decision")

it("says what is missing before the first review", async () => {
  await open(NO_REVIEW)
  const status = section("Learning from results")
  expect(status.getByText(NO_REVIEW.weights_text)).toBeVisible()
  expect(status.getByText(NO_REVIEW.lessons_text)).toBeVisible()
  expect(status.getByText(NO_REVIEW.next_review_text)).toBeVisible()
  for (const [name, text] of [
    ["Waiting for your decision", NO_REVIEW.nothing_waiting_text],
    ["Newest review", NO_REVIEW.no_review_text],
    ["Parts of the ratings", NO_REVIEW.no_changes_text],
    ["Lessons in use", NO_REVIEW.no_lessons_text],
    ["Record of the model", NO_REVIEW.own_record.text],
  ] as const) {
    expect(section(name).getByText(text ?? "")).toBeVisible()
  }
  expect(screen.queryByRole("region", { name: "Other proposals" })).toBeNull()
  expect(navigation()).toHaveTextContent(/^Learning$/)
  for (const note of NO_REVIEW.notes) {
    expect(screen.getByText(note)).toBeVisible()
  }
})

it("says why it could not be loaded", async () => {
  fakeApi({ [ALL]: httpError(500, "The file is locked.") })
  renderApp("/learning")
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "What was learned could not be loaded" + "The file is locked."
  )
})

it("shows the evidence of a proposal that waits", async () => {
  await open(WITH_PROPOSALS)
  const table = screen.getByRole("table", {
    name: "Proposed weights that wait",
  })
  const row = within(table).getByRole("row", { name: /Volume/ })
  for (const text of [
    "1 → 0.75",
    "1,178",
    "-3.10%",
    "999",
    "-0.35%",
    "-2.39 ±1.17",
    "12",
    "-0.004",
    "8 of 10",
  ]) {
    expect(within(row).getByText(text)).toBeVisible()
  }
  const waiting = section("Waiting for your decision")
  expect(waiting.getByText(LESSON.content.lesson)).toBeVisible()
  expect(waiting.getByText(LESSON.content.why)).toBeVisible()
  expect(waiting.getByText(LESSON.content.basis)).toBeVisible()
  expect(navigation()).toHaveTextContent("2 waiting for your decision")
})

it("has buttons only for what waits for a decision", async () => {
  await open(WITH_PROPOSALS)
  const names = screen
    .getAllByRole("button", { name: /^(Approve|Reject)/ })
    .map((own) => own.getAttribute("aria-label"))
  expect(names).toEqual([
    "Approve: Volume, Medium-term",
    "Reject: Volume, Medium-term",
    `Approve: ${LESSON.text}`,
    `Reject: ${LESSON.text}`,
  ])
  const others = section("Other proposals")
  for (const own of [FEW_WEIGHT, FEW_LESSON, SAMPLE_LESSON]) {
    expect(others.getByText(own.not_actionable_text ?? "")).toBeVisible()
  }
  expect(others.queryByRole("button", { name: /Approve|Reject/ })).toBeNull()
  // The mark of a sample, and one notice about all samples.
  expect(others.getAllByRole("button", { name: "SAMPLE" })).toHaveLength(1)
  expect(screen.getAllByText("Where the lessons come from.")).toHaveLength(1)
})

it.each([
  ["a weight from 19 cases", { weight_proposals: [FEW_WEIGHT] }],
  ["a lesson from 19 cases", { lesson_proposals: [FEW_LESSON] }],
  ["a sample lesson", { lesson_proposals: [SAMPLE_LESSON] }],
])("never offers a decision about %s", async (_, proposals) => {
  await open({
    ...WITH_PROPOSALS,
    weight_proposals: [],
    lesson_proposals: [],
    waiting: 0,
    nothing_waiting_text: NO_REVIEW.nothing_waiting_text,
    ...proposals,
  })
  expect(section("Other proposals").getByText(/^Proposal \d/)).toBeVisible()
  expect(screen.queryByRole("button", { name: /Approve|Reject/ })).toBeNull()
  expect(
    section("Waiting for your decision").getByText("No proposal waits.")
  ).toBeVisible()
})

it("shows the review per strategy, with marks for few cases and dates", async () => {
  await open(WITH_PROPOSALS)
  const short = within(screen.getByRole("table", { name: "Parts: Short-term" }))
  const trigger = within(short.getByRole("row", { name: /Entry trigger/ }))
  expect(trigger.getAllByText("too few cases")).toHaveLength(1)
  expect(trigger.getByText("too few dates")).toBeVisible()
  expect(trigger.getByText("Too few live cases")).toBeVisible()
  expect(
    trigger.getByText("No proposal: only 19 live cases where it was on.")
  ).toBeVisible()
  const medium = within(
    screen.getByRole("table", { name: "Parts: Medium-term" })
  )
  expect(medium.getByRole("row", { name: /^Quality/ })).toHaveTextContent(
    "Never a proposal: past quality is not known."
  )

  const review = section("Newest review")
  const news = within(review.getByRole("table", { name: "News adjustment" }))
  expect(news.getByRole("row", { name: /Above zero/ })).toHaveTextContent(
    "12+1.20%60.0%too few cases"
  )
  const outlooks = within(
    review.getByRole("table", { name: "Scored outlooks" })
  )
  expect(outlooks.getByRole("row", { name: /Analyst/ })).toHaveTextContent(
    "Kind of news: Analyst rating2440.0%60.0%Short-term–"
  )
  expect(outlooks.getByRole("row", { name: /Energy/ })).toHaveTextContent(
    "too few cases"
  )
  const misses = within(review.getByRole("table", { name: "Largest misses" }))
  expect(misses.getByRole("row", { name: /AAA/ })).toHaveTextContent("-7.50%")
})

it("asks before it approves, then says what changed", async () => {
  let state = WITH_PROPOSALS
  const { sent, fetchMock } = await open(WITH_PROPOSALS, {
    [ALL]: () => ok(state),
    [APPROVE]: () => {
      state = WEIGHT_APPROVED
      return ok({ ...state, message: "Approved. The next scan run uses it." })
    },
  })
  await user.click(button("Approve: Volume, Medium-term"))
  let dialog = within(screen.getByRole("alertdialog"))
  expect(dialog.getByText(WEIGHT.approve_question)).toBeVisible()
  await user.click(dialog.getByRole("button", { name: "Cancel" }))
  expect(screen.queryByRole("alertdialog")).toBeNull()
  expect(sent()).toEqual([])

  const metaLoads = () =>
    fetchMock.mock.calls.filter(([{ url }]) => url.endsWith("/api/meta")).length
  const before = metaLoads()
  await user.click(button("Approve: Volume, Medium-term"))
  dialog = within(screen.getByRole("alertdialog"))
  await user.click(dialog.getByRole("button", { name: "Approve" }))
  await waitFor(() => {
    expect(decision()).toHaveTextContent("Approved. The next scan run uses it.")
  })
  expect(decision()).toHaveFocus()
  expect(sent()).toEqual([APPROVE])
  expect(screen.queryByRole("alertdialog")).toBeNull()
  expect(screen.queryByRole("button", { name: /Approve: Volume/ })).toBeNull()
  expect(navigation()).toHaveTextContent("1 waiting for your decision")
  expect(
    section("Other proposals").getByText(/Proposal 1: approved/)
  ).toBeVisible()
  // The shares of the parts in the meta data are those of the weights in effect.
  await waitFor(() => {
    expect(metaLoads()).toBe(before + 1)
  })
  await user.click(button("Dismiss"))
  expect(decision()).toBeEmptyDOMElement()
})

it("asks before it approves a lesson", async () => {
  const { sent } = await open(WITH_PROPOSALS, {
    "POST /api/learning/proposals/3/approve": ok({
      ...LESSON_IN_USE,
      message: "Approved. Lesson 3 is given.",
    }),
  })
  await user.click(button(`Approve: ${LESSON.text}`))
  const dialog = within(screen.getByRole("alertdialog"))
  expect(dialog.getByText(LESSON.text)).toBeVisible()
  expect(dialog.getByText(LESSON.approve_question)).toBeVisible()
  await user.click(dialog.getByRole("button", { name: "Approve" }))
  expect(await screen.findByText("Approved. Lesson 3 is given.")).toBeVisible()
  expect(sent()).toEqual(["POST /api/learning/proposals/3/approve"])
})

it("rejects without a question", async () => {
  const { sent } = await open(WITH_PROPOSALS, {
    [REJECT]: ok({
      ...WITH_PROPOSALS,
      weight_proposals: [],
      waiting: 1,
      message: "Rejected proposal 1. Nothing changes.",
    }),
  })
  await user.click(button("Reject: Volume, Medium-term"))
  expect(
    await screen.findByText("Rejected proposal 1. Nothing changes.")
  ).toBeVisible()
  expect(screen.queryByRole("alertdialog")).toBeNull()
  expect(sent()).toEqual([REJECT])
  expect(navigation()).toHaveTextContent("1 waiting for your decision")
})

it("says why a decision was refused, and loads what is true now", async () => {
  let state = WITH_PROPOSALS
  await open(WITH_PROPOSALS, {
    [ALL]: () => ok(state),
    [COUNT]: () => ok({ waiting: state.waiting }),
    [APPROVE]: () => {
      // Another window was faster.
      state = WEIGHT_APPROVED
      return httpError(409, "The proposal 1 was approved already.")
    },
  })
  await user.click(button("Approve: Volume, Medium-term"))
  await user.click(button("Approve"))
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "The proposal 1 was approved already."
  )
  expect(screen.queryByRole("alertdialog")).toBeNull()
  await waitFor(() => {
    expect(screen.queryByRole("button", { name: /Approve: Volume/ })).toBeNull()
  })
  expect(navigation()).toHaveTextContent("1 waiting for your decision")
  // The reason stays although the proposal is gone.
  expect(screen.getByRole("alert")).toBeVisible()
})

it("marks a changed weight and takes the change back", async () => {
  const UNDO = "POST /api/learning/weights/1/undo"
  const { sent } = await open(WEIGHT_APPROVED, {
    [UNDO]: ok({ ...WITH_PROPOSALS, message: "Taken back." }),
  })
  const weights = section("Parts of the ratings")
  const row = weights.getByRole("row", { name: /Medium-term Volume/ })
  expect(row).toHaveTextContent("0.751changed")
  expect(weights.getAllByText("changed")).toHaveLength(1)
  await user.click(button("Take back version 1"))
  const dialog = within(screen.getByRole("alertdialog"))
  expect(
    dialog.getByText("The change of its weight is taken back.")
  ).toBeVisible()
  expect(sent()).toEqual([])
  await user.click(dialog.getByRole("button", { name: "Take back" }))
  expect(await screen.findByText("Taken back.")).toBeVisible()
  expect(sent()).toEqual([UNDO])
  expect(weights.queryByText("changed")).toBeNull()
})

it("cannot take back what the API says cannot be", async () => {
  await open({
    ...WEIGHT_APPROVED,
    weights_versions: WEIGHT_APPROVED.weights_versions.map((own) => ({
      ...own,
      can_be_undone: false,
      undo_question: null,
    })),
  })
  expect(screen.getByText(/weight changed from 1 to 0\.75/)).toBeVisible()
  expect(screen.queryByRole("button", { name: /Take back/ })).toBeNull()
})

it("shows the lessons in use and removes one", async () => {
  const REMOVE = "DELETE /api/learning/lessons/3"
  const { sent } = await open(LESSON_IN_USE, {
    [REMOVE]: ok({ ...NO_REVIEW, message: "Removed lesson 3." }),
  })
  const lessons = section("Lessons in use")
  expect(lessons.getByText("LOOK AGAIN")).toBeVisible()
  expect(
    lessons.getByText("By now 60.0% of 40 outlooks came true.")
  ).toBeVisible()
  await user.click(button(`Remove: ${LESSON.text}`))
  const dialog = within(screen.getByRole("alertdialog"))
  expect(
    dialog.getByText("The AI model is no longer given this lesson.")
  ).toBeVisible()
  await user.click(dialog.getByRole("button", { name: "Remove" }))
  expect(await screen.findByText("Removed lesson 3.")).toBeVisible()
  expect(sent()).toEqual([REMOVE])
  expect(lessons.getByText("No lesson has been approved yet.")).toBeVisible()
})

it("shows what the model is told about its record", async () => {
  await open(LESSON_IN_USE)
  const record = section("Record of the model")
  expect(record.getByText("20 of 43 outlooks came true.")).toBeVisible()
  expect(record.getByRole("row", { name: /^20 sessions/ })).toHaveTextContent(
    "20 sessions, 60 to under 70%3517"
  )
  expect(record.getByRole("row", { name: /^60 sessions/ })).toHaveTextContent(
    "too few cases"
  )
})

it("makes a review, says that it runs and what came of it", async () => {
  let finish: (answer: Answer) => void = () => undefined
  const { sent } = await open(NO_REVIEW, {
    [REVIEW]: () => new Promise<Answer>((resolve) => (finish = resolve)),
  })
  await user.click(button("Review now"))
  expect(await screen.findByText("A review is being made.")).toBeVisible()
  expect(button("Review now")).toBeDisabled()

  // It goes on when the user looks at another page and comes back.
  await user.click(screen.getByRole("link", { name: "Track record" }))
  await user.click(navigation())
  expect(await screen.findByText("A review is being made.")).toBeVisible()
  finish(ok({ ...WITH_PROPOSALS, message: "Review 1 is stored." }))
  expect(await screen.findByText("Review 1 is stored.")).toBeVisible()
  expect(button("Review now")).toBeEnabled()
  expect(button("Approve: Volume, Medium-term")).toBeVisible()
  expect(navigation()).toHaveTextContent("2 waiting for your decision")
  expect(sent()).toEqual([REVIEW])
})

it("says why there can be no review now", async () => {
  await open(NO_REVIEW, {
    [REVIEW]: httpError(409, "A scan run is changing the data."),
  })
  await user.click(button("Review now"))
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "A scan run is changing the data."
  )
  await waitFor(() => {
    expect(button("Review now")).toBeEnabled()
  })
})

it("shows a review that runs since before a reload, and starts no second", async () => {
  let state: Learning = { ...NO_REVIEW, review_running: true }
  const { sent } = await open(state, { [ALL]: () => ok(state) })
  expect(screen.getByText("A review is being made.")).toBeVisible()
  expect(button("Review now")).toBeDisabled()
  state = WITH_PROPOSALS
  await waitFor(
    () => {
      expect(button("Review now")).toBeEnabled()
    },
    { timeout: 5000 }
  )
  expect(button("Approve: Volume, Medium-term")).toBeVisible()
  expect(navigation()).toHaveTextContent("2 waiting for your decision")
  expect(sent()).toEqual([])
}, 10_000)
