import { render, screen } from "@testing-library/react"
import { expect, it } from "vitest"

import { RatingChip } from "./RatingChip"

it("shows the number on the given colour and names the rating", () => {
  render(
    <RatingChip label="Long-term" value={63.9} color="rgb(200, 210, 90)" />
  )
  const chip = screen.getByRole("img", { name: "Long-term: 64 of 100" })
  expect(chip).toHaveTextContent("64")
  expect(chip).toHaveStyle({ backgroundColor: "rgb(200, 210, 90)" })
})

it("shows a rating of zero as a number", () => {
  render(<RatingChip label="Medium-term" value={0} color="rgb(1, 2, 3)" />)
  expect(
    screen.getByRole("img", { name: "Medium-term: 0 of 100" })
  ).toHaveTextContent("0")
})

it("says when the rating is unknown", () => {
  render(<RatingChip label="Medium-term" value={null} color={null} />)
  const chip = screen.getByRole("img", { name: "Medium-term: unknown" })
  expect(chip).toHaveTextContent("–")
  expect(chip.style.backgroundColor).toBe("")
})
