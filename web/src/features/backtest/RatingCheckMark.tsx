import { Link } from "react-router"

import { useLatestBacktest, useMeta } from "@/api/queries"
import type { Strategy } from "@/api/types"
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip"

import { CheckLabel } from "./CheckLabel"
import { findMainCheck } from "./statistics"
import { ratingBandsLink } from "./view"

/**
 * Beside a rating: whether the backtest confirms it, at the first horizon that
 * it is meant for and all days. It says that only the signs are covered, and links to the rating bands. Nothing
 * without a stored backtest.
 */
export function RatingCheckMark({ strategy }: { strategy: Strategy }) {
  const { data: backtest } = useLatestBacktest()
  const { data: meta } = useMeta()
  const check = backtest && findMainCheck(backtest, strategy)
  if (!check) return null
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Link
          to={ratingBandsLink(check.horizon)}
          className="inline-flex rounded-xs text-xs"
        >
          <CheckLabel
            check={check}
            className="underline decoration-dotted underline-offset-3"
          />{" "}
          <span className="ml-1 whitespace-nowrap text-muted-foreground">
            (signs part only)
          </span>
        </Link>
      </TooltipTrigger>
      <TooltipContent>
        <div>
          <p>{check.sentence}</p>
          <p>{meta?.rating.check_scope}</p>
        </div>
      </TooltipContent>
    </Tooltip>
  )
}
