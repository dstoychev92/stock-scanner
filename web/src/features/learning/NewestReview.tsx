import type { Learning, LearningPart, LearningReview } from "@/api/types"
import { FiguresOrReason } from "@/components/FiguresOrReason"
import { AdjustmentTables } from "@/features/trackRecord/AdjustmentTables"
import { formatLocalTime, formatPartWeight } from "@/lib/format"

import { EvidenceTable } from "./EvidenceTable"
import { OutlookSummary } from "./OutlookSummary"
import { Part } from "./Part"
import { Reason } from "./Reason"

/** What the newest review found, per strategy, or that there is none yet. */
export function NewestReview({ learning }: { learning: Learning }) {
  const { review, texts } = learning
  if (review === null) return <Reason>{learning.no_review_text}</Reason>
  const { adjustment } = review
  return (
    <>
      <p>
        Made on{" "}
        <time dateTime={review.reviewed_at} className="tabular-nums">
          {formatLocalTime(review.reviewed_at)}
        </time>
        . {review.text}
      </p>
      {byStrategy(review).map((parts) => (
        <StrategyParts
          key={parts[0].strategy}
          parts={parts}
          texts={learning.texts}
        />
      ))}
      <Part
        name={texts.adjustment.name}
        description={texts.adjustment.description}
      >
        <FiguresOrReason missing={adjustment.missing}>
          <AdjustmentTables
            name={texts.adjustment.name}
            adjustment={adjustment}
            tooFewCases={review.few_adjustments}
          />
        </FiguresOrReason>
      </Part>
      <OutlookSummary learning={learning} review={review} />
    </>
  )
}

type Parts = [LearningPart, ...LearningPart[]]

/** The parts of each strategy, in the order of the API: company quality comes last. */
function byStrategy({ parts }: LearningReview): Parts[] {
  const strategies = new Map<LearningPart["strategy"], Parts>()
  for (const part of parts) {
    const own = strategies.get(part.strategy)
    if (own) own.push(part)
    else strategies.set(part.strategy, [part])
  }
  return [...strategies.values()]
}

function StrategyParts({
  parts,
  texts,
}: {
  parts: Parts
  texts: Learning["texts"]
}) {
  const [{ strategy_name: name, horizon }] = parts
  return (
    <Part name={`${name}, over ${horizon} sessions`}>
      <EvidenceTable
        label={`Parts: ${name}`}
        nameHeading="Part"
        weightHeading="Weight at review"
        resultHeading="Result"
        texts={texts}
        rows={parts.map((part) => ({
          id: part.part,
          name: part.name,
          weight: formatPartWeight(part.weight),
          evidence: part,
          result: (
            <div className="min-w-72">
              <p className="font-medium">{part.verdict_name}</p>
              <p className="text-muted-foreground">{part.verdict_text}</p>
            </div>
          ),
        }))}
      />
    </Part>
  )
}
