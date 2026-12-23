import { render } from "@testing-library/react"
import { expect, it } from "vitest"

import { DifferenceBar } from "./DifferenceBar"
import { scaleOf } from "./scale"

function barOf(value: number, values: (number | null)[]) {
  const { container } = render(
    <DifferenceBar value={value} scale={scaleOf(values)} />
  )
  const bar = container.querySelector<HTMLElement>("span > span")
  return [bar?.style.left, bar?.style.width, bar?.className.includes("below")]
}

it("goes from the zero line to the left or to the right", () => {
  const values = [-0.01, null, 0.03, 0]
  expect(barOf(-0.01, values)).toEqual(["0%", "25%", true])
  expect(barOf(0.03, values)).toEqual(["25%", "75%", false])
  expect(barOf(0.015, values)).toEqual(["25%", "37.5%", false])
  expect(barOf(0, values)).toEqual(["25%", "0%", false])
})

it("has a zero line also where all values have the same sign, or are zero", () => {
  expect(barOf(-0.01, [-0.01, -0.02])).toEqual(["50%", "50%", true])
  expect(barOf(0, [0])).toEqual(["0%", "0%", false])
})
