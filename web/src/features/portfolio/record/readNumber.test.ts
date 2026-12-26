import { expect, it } from "vitest"

import { readNumber } from "./readNumber"

it.each([
  ["12", "12"],
  [" 12.5 ", "12.5"],
  ["12,5", "12.5"],
  [",5", ".5"],
  ["-3", "-3"],
])("reads %j as %s", (typed, number) => {
  expect(readNumber(typed)).toBe(number)
})

it.each(["", "abc", "1,250.50", "1.250,50", "1,250,000", "1e5", "1 250", "."])(
  "does not guess what %j means",
  (typed) => {
    expect(readNumber(typed)).toBeNull()
  }
)
