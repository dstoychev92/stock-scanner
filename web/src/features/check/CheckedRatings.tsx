import type { CheckedStock, Meta } from "@/api/types"
import { Hint } from "@/components/Hint"
import { RatingChip } from "@/components/RatingChip"
import { SIGNAL_TAG } from "@/components/signalTag"
import { EarningsSection } from "@/features/scanner/EarningsSection"
import { formatLocalTime, formatPoints } from "@/lib/format"

interface CheckedRatingsProps {
  rated: CheckedStock
  meta: Meta
}

/** The ratings of a checked stock, its active signals and its next report. */
export function CheckedRatings({ rated, meta }: CheckedRatingsProps) {
  const { quality } = rated
  const active = meta.signals.filter(({ id }) => rated.signals.includes(id))
  return (
    <>
      <section aria-label="Ratings" className="flex flex-col gap-1.5">
        <h3 className="font-semibold">
          <Hint text={meta.buy_rating.description}>{meta.buy_rating.name}</Hint>
        </h3>
        <ul className="flex flex-col gap-1 tabular-nums">
          {meta.variants.map(({ id, name, description }) => {
            const rating = rated.ratings[id]
            return (
              <li key={id} className="flex items-center gap-2">
                <span className="w-19 shrink-0">
                  <Hint text={description}>{name}</Hint>
                </span>
                <RatingChip
                  label={name}
                  value={rating.buy}
                  color={rating.color}
                  isTimingOnly={rating.timing_only}
                />
                <span>
                  {formatPoints(rating.buy)}, with a timing of{" "}
                  {formatPoints(rating.timing)}
                </span>
              </li>
            )
          })}
          {quality?.rating != null && (
            <li className="flex items-center gap-2">
              <span className="w-19 shrink-0">
                <Hint text={meta.quality.description}>{meta.quality.name}</Hint>
              </span>
              <RatingChip
                label={meta.quality.name}
                value={quality.rating}
                color={quality.color}
              />
              <span>
                {formatPoints(quality.rating)}, from figures downloaded{" "}
                <time dateTime={quality.fetched_at}>
                  {formatLocalTime(quality.fetched_at)}
                </time>
              </span>
            </li>
          )}
        </ul>
        {rated.timing_only_reason !== null && (
          <p>No quality rating. {rated.timing_only_reason}</p>
        )}
      </section>
      <section aria-label="Active signals" className="flex flex-col gap-1">
        <h3 className="font-semibold">Active signals</h3>
        {active.length === 0 ? (
          <p className="text-muted-foreground">No signal is active.</p>
        ) : (
          <ul className="flex flex-wrap gap-x-4 gap-y-1">
            {active.map(({ id, name, description }) => (
              <li key={id} className="flex items-center gap-1.5">
                <span className={SIGNAL_TAG}>{id}</span>
                <Hint text={description}>{name}</Hint>
              </li>
            ))}
          </ul>
        )}
      </section>
      <EarningsSection earnings={rated.earnings} meta={meta} />
    </>
  )
}
