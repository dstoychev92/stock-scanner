import type { ReactNode } from "react"
import { Link } from "react-router"

import {
  useCheckAnswer,
  useCheckError,
  useRunCheck,
  useRunningCheck,
} from "@/api/queries"
import type { Explanation, ExplanationAnswer, Meta, ScanRow } from "@/api/types"
import { checkPath } from "@/app/sections"
import { LogSourceTag } from "@/components/LogSourceTag"
import { Button } from "@/components/ui/button"
import { CheckProgress } from "@/features/check/CheckProgress"
import { formatDate, formatLocalTime } from "@/lib/format"
import { cn } from "@/lib/utils"

import {
  ExplainedInvalidation,
  NewsAdjustment,
  OutlookText,
  SampleNotice,
  WrittenBy,
} from "./ExplanationParts"
import { hasExplanation } from "./filterStocks"
import { InvalidationLevel } from "./InvalidationLevel"
import { isOfAnotherDay } from "./isOfAnotherDay"

interface AssessmentSectionsProps {
  row: ScanRow
  meta: Meta
  /** Undefined while it is loading. */
  answer: ExplanationAnswer | undefined
  error: Error | null
}

/**
 * Why the stock is rated as it is, and the outlook. Without a text they say why there is none, and
 * a button has one written. Only the button does: a text can cost money.
 */
export function AssessmentSections({
  row,
  meta,
  answer,
  error,
}: AssessmentSectionsProps) {
  const isWriting = useRunningCheck() === row.ticker
  const isLoading = answer === undefined && error === null
  const isBusy = isLoading || (isWriting && !answer?.explanation)
  // About the height of a short text, so that what is below stays in place.
  const isReserved = isLoading && hasExplanation(row)
  const { why, outlook } = meta.explanation
  if (answer?.explanation) {
    const { explanation } = answer
    return (
      <>
        <Section
          title={why}
          notice={<SampleNotice explanation={explanation} />}
        >
          {/* Once for both sections: they come from the same text. */}
          <TextOrigin answer={answer} explanation={explanation} />
          {isOfAnotherDay(answer) && <OtherDay answer={answer} />}
          <p>{explanation.why_now}</p>
          <NewsAdjustment
            explanation={explanation}
            rated={row.ratings}
            meta={meta}
          />
          {isOfAnotherDay(answer) ? (
            <ExplainedInvalidation explanation={explanation} />
          ) : (
            <div>
              <InvalidationLevel level={row.invalidation} meta={meta} />
              <p>{explanation.invalidation.text}</p>
            </div>
          )}
        </Section>
        <Section title={outlook}>
          <OutlookText explanation={explanation} meta={meta} />
        </Section>
      </>
    )
  }
  let reason: ReactNode
  let noOutlook = "There is no outlook without a written assessment."
  if (isLoading) {
    reason = <p className="text-muted-foreground">Loading the assessment…</p>
    noOutlook = "Loading the outlook…"
  } else if (isWriting) {
    reason = (
      <p role="status">
        <CheckProgress ticker={row.ticker} />
      </p>
    )
    noOutlook = "The outlook is written in the same step."
  } else if (answer) {
    reason = <NotWritten answer={answer} />
  } else {
    reason = (
      <p role="alert" className="text-muted-foreground">
        The assessment could not be loaded. {error?.message}
      </p>
    )
    noOutlook = "The outlook could not be loaded."
  }
  return (
    <>
      <Section
        title={why}
        isBusy={isBusy}
        className={isReserved ? "min-h-63" : "min-h-32"}
      >
        {reason}
        <InvalidationLevel level={row.invalidation} meta={meta} />
      </Section>
      <Section
        title={outlook}
        isBusy={isBusy}
        className={cn(isReserved && "min-h-34.5")}
      >
        <p className="text-muted-foreground">{noOutlook}</p>
      </Section>
    </>
  )
}

/** Why there is no text, or why the last check wrote none, and the button that has one written. */
function NotWritten({ answer }: { answer: ExplanationAnswer }) {
  const { ticker, message, created_at: triedAt, can_write } = answer
  const { mutate } = useRunCheck()
  const isChecking = useRunningCheck() !== null
  const refusal = useCheckError(ticker)
  const check = useCheckAnswer(ticker)
  const problem = check?.message ?? null
  return (
    <>
      {refusal ? (
        <p role="alert" className="text-destructive">
          {refusal.message}
        </p>
      ) : problem !== null ? (
        <div role="alert">
          {check?.not_rated.map((reason) => (
            <p key={reason}>Not rated: {reason}</p>
          ))}
          <p>
            {problem} <CheckLink ticker={ticker} />
          </p>
        </div>
      ) : (
        <p className="text-muted-foreground">
          {message}
          {triedAt !== null && ` (${formatLocalTime(triedAt)})`}
        </p>
      )}
      {can_write && (
        <div>
          <Button
            size="sm"
            variant="outline"
            disabled={isChecking}
            onClick={() => {
              mutate({ ticker, refresh: false })
            }}
          >
            Write assessment
          </Button>
        </div>
      )}
    </>
  )
}

interface SectionProps {
  title: string
  /** Above the heading. */
  notice?: ReactNode
  isBusy?: boolean
  className?: string
  children: ReactNode
}

function Section({
  title,
  notice,
  isBusy = false,
  className,
  children,
}: SectionProps) {
  return (
    <section
      aria-label={title}
      aria-busy={isBusy}
      className={cn("flex shrink-0 flex-col gap-1.5", className)}
    >
      {notice}
      <h3 className="font-semibold">{title}</h3>
      {children}
    </section>
  )
}

interface TextOriginProps {
  answer: ExplanationAnswer
  explanation: Explanation
}

/** From when the data of a text is, who wrote it and when, and a mark if a check did. */
function TextOrigin({ answer, explanation }: TextOriginProps) {
  const { as_of, created_at, source } = answer
  return (
    <div className="flex items-baseline gap-1.5 text-xs text-muted-foreground">
      <p>
        {as_of !== null && (
          <>
            Data: close of <DateOf date={as_of} /> ·{" "}
          </>
        )}
        <WrittenBy explanation={explanation} createdAt={created_at} />
      </p>
      {source && <LogSourceTag source={source} />}
    </div>
  )
}

/** That a text is newer than the figures around it. */
function OtherDay({ answer }: { answer: ExplanationAnswer }) {
  const { ticker, as_of, scan_date } = answer
  if (as_of === null) return null
  return (
    <p>
      This text is from a check as of <DateOf date={as_of} />; the figures below
      are from the scan of <DateOf date={scan_date} />.{" "}
      <CheckLink ticker={ticker} />
    </p>
  )
}

function DateOf({ date }: { date: string }) {
  return (
    <time dateTime={date} className="whitespace-nowrap tabular-nums">
      {formatDate(date)}
    </time>
  )
}

function CheckLink({ ticker }: { ticker: string }) {
  return (
    <Link to={checkPath(ticker)} className="underline underline-offset-2">
      Open the check
    </Link>
  )
}
