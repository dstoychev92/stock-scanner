import type { Meta, Position, Purchase } from "@/api/types"

import { DateText } from "./DateText"
import { PurchaseComparison } from "./PurchaseComparison"

interface PurchaseSectionProps {
  purchase: Purchase
  position: Position
  meta: Meta
  /** Whether it is the first one on the page, which starts open. */
  isFirst: boolean
}

/** A purchase: what the app showed then beside what it shows now, and what became of its levels. */
export function PurchaseSection({
  purchase,
  position,
  meta,
  isFirst,
}: PurchaseSectionProps) {
  const { date, snapshot, plan, invalidation } = purchase
  return (
    <details open={isFirst} className="group/purchase">
      <summary className="cursor-pointer text-sm font-semibold">
        Purchase of <DateText date={date} />
      </summary>
      <div className="flex flex-col items-start gap-4 pt-2">
        {snapshot.date_note !== null && (
          <p className="border-l-4 py-0.5 pl-3 font-medium">
            {snapshot.date_note}
          </p>
        )}
        <PurchaseComparison
          snapshot={snapshot}
          position={position}
          meta={meta}
        />
        {(plan ?? invalidation) && (
          <section
            aria-label="Since the purchase"
            className="flex flex-col gap-1"
          >
            <h3 className="font-semibold">Since the purchase</h3>
            {plan && (
              <>
                <h4 className="font-medium">
                  {plan.name}, set from the price paid
                </h4>
                <ul className="list-disc pl-4">
                  {plan.sentences.map((sentence) => (
                    <li key={sentence}>{sentence}</li>
                  ))}
                </ul>
              </>
            )}
            {invalidation && <p>{invalidation.sentence}</p>}
          </section>
        )}
      </div>
    </details>
  )
}
