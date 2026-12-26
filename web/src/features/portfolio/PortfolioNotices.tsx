import { Link } from "react-router"

import type { Portfolio } from "@/api/types"
import { positionPath } from "@/app/sections"

/** What to know about single positions, with a link to each, and the splits to decide on. */
export function PortfolioNotices({ portfolio }: { portfolio: Portfolio }) {
  const positions = [
    ...portfolio.open_positions,
    ...portfolio.closed_positions,
  ].filter(({ notices }) => notices.length > 0)
  const said = new Set(positions.flatMap(({ notices }) => notices))
  // Those of stocks whose records do not add up have no position to lead to.
  const others = portfolio.totals.waiting_splits.filter(
    (sentence) => !said.has(sentence)
  )
  if (positions.length === 0 && others.length === 0) return null
  return (
    <ul
      aria-label="To check"
      className="flex flex-col gap-0.5 border-l-4 py-0.5 pl-3"
    >
      {positions.map(({ id, ticker, notices }) => (
        <li key={id}>
          {notices.join(" ")}{" "}
          <Link to={positionPath(id)} className="underline underline-offset-2">
            Open the position in {ticker}
          </Link>
        </li>
      ))}
      {others.map((sentence) => (
        <li key={sentence}>{sentence}</li>
      ))}
    </ul>
  )
}
