import type { RatingCheck } from "@/api/types"
import { formatCorrelation } from "@/lib/format"

import { CheckLabel } from "./CheckLabel"

/** Whether the backtest confirms a rating, and the correlations that say so. */
export function RatingCheckSummary({ check }: { check: RatingCheck }) {
  return (
    <div className="flex flex-col gap-1.5 border-l-4 border-foreground py-1 pl-3">
      <p className="text-sm font-semibold">
        <CheckLabel check={check} />
      </p>
      <p>{check.sentence}</p>
      <div>
        <p className="text-xs text-muted-foreground">
          Rank correlation of the bands with their results: +1 if every higher
          band did better, -1 if every higher band did worse.
        </p>
        <ul>
          {check.validations.map(({ measure, correlation, sentence }) => (
            <li key={measure} className="flex gap-2">
              <span className="w-14 shrink-0 text-right font-medium tabular-nums">
                {formatCorrelation(correlation)}
              </span>
              <span>{sentence}</span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}
