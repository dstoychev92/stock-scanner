import type { Meta, ScanRow } from "@/api/types"
import { Hint } from "@/components/Hint"
import { ScoreBar } from "@/components/ScoreBar"
import { formatScore } from "@/lib/format"
import { cn } from "@/lib/utils"

interface RatingBreakdownProps {
  row: ScanRow
  meta: Meta
}

/** The scores of the signal groups with their signals. */
export function RatingBreakdown({ row, meta }: RatingBreakdownProps) {
  return (
    <section aria-label="Signals by group" className="flex flex-col gap-2">
      <h3 className="font-semibold">Signals by group</h3>
      <ul className="divide-y border-y">
        {meta.signal_groups.map((group) => (
          <li key={group.id} className="flex flex-col gap-0.5 py-1">
            <GroupScore
              name={group.name}
              score={row.group_scores[group.id] ?? null}
            />
            <ul className="flex flex-wrap gap-x-3">
              {meta.signals
                .filter((signal) => signal.group === group.id)
                .map(({ id, name, description }) => {
                  const isActive = row.signals.includes(id)
                  return (
                    <li
                      key={id}
                      className={cn(
                        "flex items-baseline gap-1 text-xs",
                        !isActive && "text-muted-foreground"
                      )}
                    >
                      <span
                        aria-hidden
                        className={cn(
                          "size-1.5 self-center rounded-full border border-current",
                          isActive && "bg-current"
                        )}
                      />
                      <Hint
                        text={description}
                        className={cn(
                          "no-underline",
                          isActive && "font-medium"
                        )}
                      >
                        {id} {name}
                      </Hint>
                      <span className="sr-only">
                        {isActive ? "active" : "not active"}
                      </span>
                    </li>
                  )
                })}
            </ul>
          </li>
        ))}
      </ul>
    </section>
  )
}

function GroupScore({ name, score }: { name: string; score: number | null }) {
  return (
    <div className="flex items-center gap-2">
      <span className="w-28 shrink-0">{name}</span>
      <ScoreBar score={score} />
      <span className="w-8 text-right font-medium tabular-nums">
        {formatScore(score)}
      </span>
    </div>
  )
}
