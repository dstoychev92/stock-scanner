import { Link } from "react-router"

import { useLatestBacktest } from "@/api/queries"
import type { TimingVariant } from "@/api/types"
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip"

import { CheckLabel } from "./CheckLabel"
import { findCheck } from "./statistics"
import { ALL_DAYS, RATING_BANDS_LINK } from "./view"

/**
 * Beside a rating: whether the backtest confirms it, for the default horizon and all days.
 * It links to the rating bands. Nothing without a stored backtest.
 */
export function RatingCheckMark({ variant }: { variant: TimingVariant }) {
  const { data: backtest } = useLatestBacktest()
  const check =
    backtest &&
    findCheck(backtest, variant, backtest.definition.default_horizon, ALL_DAYS)
  if (!check) return null
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Link to={RATING_BANDS_LINK} className="inline-flex rounded-xs text-xs">
          <CheckLabel
            check={check}
            className="underline decoration-dotted underline-offset-3"
          />
        </Link>
      </TooltipTrigger>
      <TooltipContent>{check.sentence}</TooltipContent>
    </Tooltip>
  )
}
