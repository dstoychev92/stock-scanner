import type { Meta, Rating, ScanRow } from "@/api/types"
import { Hint } from "@/components/Hint"
import { formatPoints, formatScore } from "@/lib/format"
import { cn } from "@/lib/utils"

interface RatingBreakdownProps {
  row: ScanRow
  meta: Meta
}

/** The scores of the signal groups with their signals, and how the ratings follow. */
export function RatingBreakdown({ row, meta }: RatingBreakdownProps) {
  return (
    <section aria-label="Rating breakdown" className="flex flex-col gap-2">
      <h3 className="font-semibold">Breakdown</h3>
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
      {meta.variants.map(({ id, name }) => (
        <RatingSum key={id} name={name} rating={row.ratings[id]} meta={meta} />
      ))}
    </section>
  )
}

function GroupScore({ name, score }: { name: string; score: number | null }) {
  return (
    <div className="flex items-center gap-2">
      <span className="w-28 shrink-0">{name}</span>
      <span aria-hidden className="h-1.5 flex-1 rounded-xs bg-muted">
        <span
          className="block h-full rounded-xs bg-muted-foreground"
          style={{ width: `${score ?? 0}%` }}
        />
      </span>
      <span className="w-8 text-right font-medium tabular-nums">
        {formatScore(score)}
      </span>
    </div>
  )
}

interface RatingSumProps {
  name: string
  rating: Rating
  meta: Meta
}

/** One line: the rating as the sum of the points that its parts add. */
function RatingSum({ name, rating, meta }: RatingSumProps) {
  const { contributions, entry_group: entryGroup } = rating
  if (contributions === null) {
    return (
      <p className="text-xs text-muted-foreground">
        The parts of {name} were not stored with this scan.
      </p>
    )
  }
  const { entry_score: entry, signal_groups: groups } = meta
  const names = new Map<string, string>(
    [...groups, entry].map((part) => [part.id, part.name])
  )
  const groupName = (id: string) => names.get(id) ?? id
  return (
    <div className="text-xs">
      <p className="tabular-nums">
        <span className="font-medium">
          {name} {formatPoints(rating.timing)}
        </span>{" "}
        ={" "}
        {Object.entries(contributions)
          .map(([id, points]) => `${groupName(id)} ${formatPoints(points)}`)
          .join(" + ")}
      </p>
      {entryGroup !== null && (
        <p className="text-muted-foreground">
          {entry.name} is the best of {entry.groups.map(groupName).join(", ")}.{" "}
          {contributions[entry.id] === 0
            ? "None of them has points here."
            : `Here ${groupName(entryGroup)} counts.`}
        </p>
      )}
    </div>
  )
}
