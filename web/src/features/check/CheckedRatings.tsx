import type { CheckedStock, Meta, SignalInfo } from "@/api/types"
import { Hint } from "@/components/Hint"
import { RatingChip } from "@/components/RatingChip"
import { SignBadge } from "@/components/SignBadge"
import { SignText } from "@/components/SignText"
import { EarningsSection } from "@/features/scanner/EarningsSection"
import { formatLocalTime, formatPoints } from "@/lib/format"

interface CheckedRatingsProps {
  rated: CheckedStock
  meta: Meta
}

/** The ratings of a checked stock, its active signals, its warning signs and its next report. */
export function CheckedRatings({ rated, meta }: CheckedRatingsProps) {
  const { quality } = rated
  const named = (ids: string[]) =>
    meta.signals.filter(({ id }) => ids.includes(id))
  const best = meta.strategies.find(({ id }) => id === rated.best_strategy)
  // A check from before the strategies has retired ratings and says nothing about them.
  const isByStrategy = meta.strategies.every(({ id }) =>
    rated.ratings.some((rating) => rating.id === id)
  )
  return (
    <>
      <section aria-label="Ratings" className="flex flex-col gap-1.5">
        <h3 className="font-semibold">
          <Hint text={meta.rating.description}>Ratings</Hint>
        </h3>
        {isByStrategy && (
          <p>
            <Hint text={meta.best_strategy.description}>
              {meta.best_strategy.name}
            </Hint>
            : {best?.name ?? meta.best_strategy.none}
          </p>
        )}
        <ul className="flex flex-col gap-1 tabular-nums">
          {rated.ratings.map((rating) => {
            const { id, name } = rating
            const strategy = meta.strategies.find((entry) => entry.id === id)
            return (
              <li key={id} className="flex items-center gap-2">
                <span className="min-w-22 shrink-0 whitespace-nowrap">
                  {strategy ? (
                    <Hint text={strategy.description}>{name}</Hint>
                  ) : (
                    name
                  )}
                </span>
                <RatingChip
                  label={name}
                  value={rating.rating}
                  color={rating.color}
                  isSignsOnly={rating.signs_only}
                />
                <span>
                  {formatPoints(rating.rating)}, with signs of{" "}
                  {formatPoints(rating.signs)}
                </span>
              </li>
            )
          })}
          {quality?.rating != null && (
            <li className="flex items-center gap-2">
              <span className="w-22 shrink-0">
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
        {rated.no_quality_reason !== null && (
          <p>No quality rating. {rated.no_quality_reason}</p>
        )}
      </section>
      <section aria-label="Active signals" className="flex flex-col gap-1">
        <h3 className="font-semibold">Active signals</h3>
        <ActiveSigns signs={named(rated.signals)} none="No signal is active." />
      </section>
      {/* A check from before the warning signs does not know them. */}
      {rated.warnings !== null && (
        <section aria-label="Warning signs" className="flex flex-col gap-1">
          <h3 className="font-semibold">Warning signs</h3>
          <ActiveSigns
            signs={named(rated.warnings)}
            none="No warning sign is active."
          />
        </section>
      )}
      <EarningsSection earnings={rated.earnings} meta={meta} />
    </>
  )
}

function ActiveSigns({ signs, none }: { signs: SignalInfo[]; none: string }) {
  if (signs.length === 0) return <p className="text-muted-foreground">{none}</p>
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1">
      {signs.map((sign) => (
        <li key={sign.id} className="flex items-center gap-1.5">
          <SignBadge kind={sign.kind}>{sign.id}</SignBadge>
          <Hint text={<SignText sign={sign} />}>{sign.name}</Hint>
        </li>
      ))}
    </ul>
  )
}
