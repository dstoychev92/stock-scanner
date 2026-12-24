/** The parts of a written explanation, for the details of a stock and for a check. */

import type { Explanation, Meta, TimingVariant } from "@/api/types"
import { Hint } from "@/components/Hint"
import { RatingChip } from "@/components/RatingChip"
import { formatAdjustment, formatLocalTime, formatScore } from "@/lib/format"

import { NewsSourceLine } from "./NewsSourceLine"

interface PartProps {
  explanation: Explanation
  meta: Meta
}

/** That the texts are only a sample; nothing for those of the AI model. */
export function SampleNotice({ explanation }: Pick<PartProps, "explanation">) {
  if (explanation.sample_notice === null) return null
  return (
    <p className="border border-dashed border-foreground/60 px-2 py-1 font-medium">
      {explanation.sample_notice}
    </p>
  )
}

/** At which price the setup fails, and what that means. */
export function ExplainedInvalidation({
  explanation: { invalidation },
}: Pick<PartProps, "explanation">) {
  return (
    <div>
      {invalidation.sentence !== null && (
        <p className="font-medium">{invalidation.sentence}</p>
      )}
      <p>{invalidation.text}</p>
    </div>
  )
}

export function Risks({ explanation, meta }: PartProps) {
  return (
    <div>
      <h4 className="font-medium">{meta.explanation.risks}</h4>
      <ul className="list-disc pl-4">
        {explanation.risks.map((risk, index) => (
          <li key={index}>{risk}</li>
        ))}
      </ul>
    </div>
  )
}

/** The outlook with the base rate beside it. */
export function OutlookText({ explanation: { outlook }, meta }: PartProps) {
  const texts = meta.explanation
  return (
    <div className="flex flex-col gap-1">
      <h3 className="font-semibold">{texts.outlook}</h3>
      <p className="text-sm font-semibold">{outlook.sentence}</p>
      <p className="tabular-nums">
        <Hint text={texts.base_rate.description}>{texts.base_rate.name}</Hint>:{" "}
        {outlook.base_rate_text}
      </p>
      <p>{outlook.difference_from_base_rate}</p>
    </div>
  )
}

/** Who wrote it, and when. */
export function WrittenBy({
  explanation,
  createdAt,
}: Pick<PartProps, "explanation"> & { createdAt: string | null }) {
  return (
    <p
      className="text-xs text-muted-foreground"
      title={explanation.answered_by ?? undefined}
    >
      {explanation.written_by}
      {createdAt !== null && (
        <>
          {" "}
          on{" "}
          <time dateTime={createdAt} className="tabular-nums">
            {formatLocalTime(createdAt)}
          </time>
        </>
      )}
    </p>
  )
}

interface NewsAdjustmentProps extends PartProps {
  /** The ratings that are adjusted. */
  rated: Record<TimingVariant, { timing_only: boolean }>
}

/** Each buy rating before and after the news; only a sentence if the news changes nothing. */
export function NewsAdjustment({
  explanation,
  rated,
  meta,
}: NewsAdjustmentProps) {
  const { points, reason, source } = explanation.news_adjustment
  const { news_adjustment: term, no_adjustment: unchanged } = meta.explanation
  const name = <Hint text={term.description}>{term.name}</Hint>
  if (points === 0) {
    return (
      <p>
        {name}: {unchanged} {reason}
      </p>
    )
  }
  return (
    <div className="flex flex-col gap-1">
      <p>{name}</p>
      <ul className="flex flex-col gap-1">
        {meta.variants.map(({ id, name: variant }) => {
          const rating = explanation.ratings[id]
          return (
            <li key={id} className="flex items-center gap-1.5 tabular-nums">
              <span>
                {variant}: base {formatScore(rating.base)}, news{" "}
                {formatAdjustment(rating.adjustment)}, final
              </span>
              <RatingChip
                label={`${variant}, final`}
                value={rating.final}
                color={rating.color}
                isTimingOnly={rated[id].timing_only}
              />
            </li>
          )
        })}
      </ul>
      <div>
        <p>{reason}</p>
        {source && <NewsSourceLine source={source} />}
      </div>
    </div>
  )
}
