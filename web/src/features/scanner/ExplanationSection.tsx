import type { Explanation, ExplanationAnswer, Meta, ScanRow } from "@/api/types"
import { formatLocalTime } from "@/lib/format"
import { cn } from "@/lib/utils"

import {
  ExplainedInvalidation,
  NewsAdjustment,
  OutlookText,
  Risks,
  SampleNotice,
  WrittenBy,
} from "./ExplanationParts"
import { hasExplanation } from "./filterStocks"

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
  return (
    <>
      <SampleNotice explanation={explanation} />
      <div className="flex flex-col gap-1.5">
        <h3 className="font-semibold">{meta.explanation.why}</h3>
        <p>{explanation.why_now}</p>
        <NewsAdjustment
          explanation={explanation}
          rated={row.ratings}
          meta={meta}
        />
        <ExplainedInvalidation explanation={explanation} />
        <Risks explanation={explanation} meta={meta} />
      </div>
      <OutlookText explanation={explanation} meta={meta} />
      <WrittenBy explanation={explanation} createdAt={createdAt} />
    </>
  )
}
