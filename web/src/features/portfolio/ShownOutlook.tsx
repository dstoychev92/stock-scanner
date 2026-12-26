import type { ReactNode } from "react"

import { useExplanation } from "@/api/queries"
import type { Meta } from "@/api/types"
import { LogSourceTag } from "@/components/LogSourceTag"
import { MARK_TAG, SAMPLE_TAG } from "@/components/markTag"
import { DASH } from "@/lib/format"
import { cn } from "@/lib/utils"

import { DateText } from "./DateText"

/** The outlook of the newest text about a stock. It is only read, never written. */
export function OutlookNow({
  ticker,
  scanDate,
  meta,
}: {
  ticker: string
  scanDate: string
  meta: Meta
}) {
  const { data: answer, error } = useExplanation(ticker, scanDate)
  if (error) return `The outlook could not be loaded. ${error.message}`
  if (!answer) return "Loading the outlook…"
  const { explanation } = answer
  if (!explanation) return answer.message ?? DASH
  return (
    <OutlookLines
      text={explanation.outlook.sentence}
      baseRate={explanation.outlook.base_rate_text}
      isSample={explanation.sample_notice !== null}
      asOf={answer.as_of}
      mark={answer.source && <LogSourceTag source={answer.source} />}
      meta={meta}
    />
  )
}

/** An outlook on the two lines of a cell: what it says, then the base rate and its date. */
export function OutlookLines({
  text,
  baseRate,
  isSample,
  asOf,
  mark,
  meta,
}: {
  text: string
  baseRate: string | null
  isSample: boolean
  asOf: string | null
  mark: ReactNode
  meta: Meta
}) {
  const { base_rate: term, sample_flag: sample } = meta.explanation
  return (
    <>
      <span className="flex flex-wrap items-baseline gap-x-1.5">
        <span className="font-medium">{text}</span>
        {isSample && (
          <span title={sample.name} className={cn(MARK_TAG, SAMPLE_TAG)}>
            {sample.id}
          </span>
        )}
        {mark}
      </span>
      <span className="block text-xs text-muted-foreground tabular-nums">
        {baseRate !== null && (
          <>
            {term.name}: {baseRate}.{" "}
          </>
        )}
        {asOf !== null && (
          <>
            As of <DateText date={asOf} />
          </>
        )}
      </span>
    </>
  )
}
