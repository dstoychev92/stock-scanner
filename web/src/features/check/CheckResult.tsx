import type { ReactNode } from "react"

import type { Check, Meta, WrittenCheck } from "@/api/types"
import { Notes } from "@/components/Notes"
import {
  ExplainedInvalidation,
  NewsAdjustment,
  OutlookText,
  Risks,
  SampleNotice,
  WrittenBy,
} from "@/features/scanner/ExplanationParts"
import { HistorySection } from "@/features/scanner/HistorySection"
import { InvalidationLevel } from "@/features/scanner/InvalidationLevel"

import { CheckData } from "./CheckData"
import { CheckedRatings } from "./CheckedRatings"
import { ReactionTable } from "./ReactionTable"
import { WhatHappened } from "./WhatHappened"

interface CheckResultProps {
  check: Check
  meta: Meta
}

// What belongs together stands side by side: the news and the price, then the text and the data.
const PAIR = "grid grid-cols-2 items-start gap-x-8 gap-y-5"

/** Everything that a check found out, and what is written about it. */
export function CheckResult({ check, meta }: CheckResultProps) {
  const { written, rated } = check
  return (
    <>
      <CheckData check={check} meta={meta} />
      {written && <SampleNotice explanation={written.explanation} />}
      {written === null && (
        <div className="border-l-4 py-0.5 pl-3">
          {check.not_rated.map((reason) => (
            <p key={reason} className="font-medium">
              Not rated: {reason}
            </p>
          ))}
          <p>{check.message}</p>
        </div>
      )}
      <div className={PAIR}>
        <WhatHappened check={check} meta={meta} />
        <Section title={meta.check.price_reaction}>
          {check.reactions.length > 0 ? (
            <>
              <ReactionTable check={check} meta={meta} />
              <Notes notes={meta.check.notes} />
            </>
          ) : (
            <p className="text-muted-foreground">{meta.check.no_news}</p>
          )}
        </Section>
      </div>
      <div className={PAIR}>
        {written && rated && (
          <Assessment written={written} rated={rated.ratings} meta={meta} />
        )}
        <div className="flex flex-col gap-5">
          {rated && (
            <Section title={meta.check.what_to_watch}>
              {written ? (
                <>
                  <ul className="list-disc pl-4">
                    {written.what_to_watch.map((item, index) => (
                      <li key={index}>{item}</li>
                    ))}
                  </ul>
                  <ExplainedInvalidation explanation={written.explanation} />
                </>
              ) : (
                <InvalidationLevel level={rated.invalidation} meta={meta} />
              )}
            </Section>
          )}
          {rated && <CheckedRatings rated={rated} meta={meta} />}
          <HistorySection ticker={check.ticker} meta={meta} />
        </div>
      </div>
    </>
  )
}

interface AssessmentProps {
  written: WrittenCheck
  rated: NonNullable<Check["rated"]>["ratings"]
  meta: Meta
}

/** The outlook, and the rest of what an explanation says. */
function Assessment({ written, rated, meta }: AssessmentProps) {
  const { explanation } = written
  const texts = meta.explanation
  const byId = Object.fromEntries(rated.map((rating) => [rating.id, rating]))
  return (
    <section aria-label={texts.name} className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h3 className="font-semibold">{texts.outlook}</h3>
        <OutlookText explanation={explanation} meta={meta} />
      </div>
      <div className="flex flex-col gap-1.5">
        <h3 className="font-semibold">{texts.why}</h3>
        <p>{explanation.why_now}</p>
        <NewsAdjustment explanation={explanation} rated={byId} meta={meta} />
        <Risks explanation={explanation} meta={meta} />
      </div>
      <div>
        <h3 className="font-semibold">{texts.company_quality}</h3>
        <p>{explanation.company_quality}</p>
      </div>
      <div>
        <h3 className="font-semibold">{texts.what_to_expect}</h3>
        <p>{explanation.what_to_expect}</p>
      </div>
      <p className="text-xs text-muted-foreground">
        <WrittenBy explanation={explanation} createdAt={written.created_at} />
      </p>
    </section>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section aria-label={title} className="flex flex-col gap-2">
      <h3 className="font-semibold">{title}</h3>
      {children}
    </section>
  )
}
