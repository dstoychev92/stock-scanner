import { Circle, CircleCheck, Contrast } from "lucide-react"

import type { Meta, Rating, ScanRow } from "@/api/types"
import { formatAdded, formatScore } from "@/lib/format"
import { cn } from "@/lib/utils"

import { RowHint } from "./RowHint"
import { SignalTags } from "./SignalTags"

const FULL_SCORE = 100
const HINT = "text-left underline decoration-dotted underline-offset-3"

interface StrategyChecklistProps {
  row: ScanRow
  rating: Rating
  strategy: Meta["strategies"][number]
  meta: Meta
}

/** The signs that a strategy looks for: which are there, and the points that each adds. */
export function StrategyChecklist({
  row,
  rating,
  strategy,
  meta,
}: StrategyChecklistProps) {
  return (
    <ul
      aria-label={`Signs for ${strategy.name}`}
      className="flex flex-wrap items-center gap-x-4 gap-y-0.5 text-xs tabular-nums"
    >
      {strategy.components.map(({ id, name, description, signals }) => {
        const component = rating.components[id]
        // One that was added to the settings after this scan has no score in it.
        if (!component) return null
        const { score, points } = component
        const { Icon, state } = stateOf(score)
        const active = signals.filter((signal) => row.signals.includes(signal))
        return (
          <li
            key={id}
            className={cn(
              "flex items-center gap-1",
              score === 0 && "text-muted-foreground"
            )}
          >
            <Icon aria-hidden className="size-3.5 shrink-0" />
            <span className="sr-only">{state}: </span>
            <RowHint text={description} className={HINT}>
              {name}
            </RowHint>
            {score > 0 && score < FULL_SCORE && (
              <span>{formatScore(score)}% met</span>
            )}
            <span className="font-medium">{formatAdded(points)}</span>
            {active.length > 0 && (
              <SignalTags signals={meta.signals} active={active} />
            )}
          </li>
        )
      })}
      {strategy.quality_weight > 0 && (
        <li>
          {rating.signs_only ? (
            <span className="text-muted-foreground">
              {meta.rating.signs_only.name}. {row.no_quality_reason}
            </span>
          ) : (
            <>
              <RowHint text={meta.quality.description} className={HINT}>
                {meta.quality.name}
              </RowHint>{" "}
              <span className="font-medium">
                {formatAdded(rating.quality_points)}
              </span>
            </>
          )}
        </li>
      )}
    </ul>
  )
}

function stateOf(score: number) {
  if (score >= FULL_SCORE) return { Icon: CircleCheck, state: "met" }
  if (score > 0) return { Icon: Contrast, state: "partly met" }
  return { Icon: Circle, state: "not met" }
}
