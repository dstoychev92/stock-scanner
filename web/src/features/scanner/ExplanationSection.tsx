import type { Explanation, ExplanationAnswer, Meta, ScanRow } from "@/api/types"
import { Hint } from "@/components/Hint"
import { RatingChip } from "@/components/RatingChip"
import { formatAdjustment, formatLocalTime, formatScore } from "@/lib/format"
import { cn } from "@/lib/utils"

import { hasExplanation } from "./filterStocks"
import { NewsSourceLine } from "./NewsSourceLine"

interface ExplanationSectionProps {
  row: ScanRow
  meta: Meta
  /** Undefined while it is loading. */
  answer: ExplanationAnswer | undefined
  error: Error | null
}

/** Why the stock is rated as it is and what to expect, or why nothing is written about it. */
export function ExplanationSection({
  row,
  meta,
  answer,
  error,
}: ExplanationSectionProps) {
  const isLoading = answer === undefined && error === null
  return (
    <section
      aria-label={meta.explanation.name}
      aria-busy={isLoading}
      className={cn(
        "flex flex-col gap-3",
        // About the height of a short explanation, so that the chart below stays in place.
        isLoading && hasExplanation(row) && "min-h-110"
      )}
    >
      {error ? (
        <p role="alert" className="text-muted-foreground">
          The explanation could not be loaded. {error.message}
        </p>
      ) : answer?.explanation ? (
        <Written
          explanation={answer.explanation}
          createdAt={answer.created_at}
          row={row}
          meta={meta}
        />
      ) : (
        <p className="text-xs text-muted-foreground">
          {answer ? answer.message : "Loading the explanation…"}
          {answer?.created_at != null &&
            ` (${formatLocalTime(answer.created_at)})`}
        </p>
      )}
    </section>
  )
}

interface WrittenProps {
  explanation: Explanation
  createdAt: string | null
  row: ScanRow
  meta: Meta
}

function Written({ explanation, createdAt, row, meta }: WrittenProps) {
  const { outlook, invalidation, risks } = explanation
  const texts = meta.explanation
  return (
    <>
      {explanation.sample_notice !== null && (
        <p className="border border-dashed border-foreground/60 px-2 py-1 font-medium">
          {explanation.sample_notice}
        </p>
      )}
      <div className="flex flex-col gap-1.5">
        <h3 className="font-semibold">{texts.why}</h3>
        <p>{explanation.why_now}</p>
        <Adjustment explanation={explanation} row={row} meta={meta} />
        <div>
          {invalidation.sentence !== null && (
            <p className="font-medium">{invalidation.sentence}</p>
          )}
          <p>{invalidation.text}</p>
        </div>
        <div>
          <h4 className="font-medium">{texts.risks}</h4>
          <ul className="list-disc pl-4">
            {risks.map((risk, index) => (
              <li key={index}>{risk}</li>
            ))}
          </ul>
        </div>
      </div>
      <div className="flex flex-col gap-1">
        <h3 className="font-semibold">{texts.outlook}</h3>
        <p className="text-sm font-semibold">{outlook.sentence}</p>
        <p className="tabular-nums">
          <Hint text={texts.base_rate.description}>{texts.base_rate.name}</Hint>
          : {outlook.base_rate_text}
        </p>
        <p>{outlook.difference_from_base_rate}</p>
      </div>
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
    </>
  )
}

/** Each buy rating before and after the news; only a sentence if the news changes nothing. */
function Adjustment({
  explanation,
  row,
  meta,
}: Omit<WrittenProps, "createdAt">) {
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
                isTimingOnly={row.ratings[id].timing_only}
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
