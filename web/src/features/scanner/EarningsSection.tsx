import type { Earnings, Meta } from "@/api/types"
import { formatSessionDate, formatSessionsAway } from "@/lib/format"

import { EarningsTag } from "./EarningsTag"
import { SelectedRowContext } from "./selectedRow"

interface EarningsSectionProps {
  earnings: Earnings | null
  meta: Meta
}

/** When the company reports next, as far as it is known. */
export function EarningsSection({ earnings, meta }: EarningsSectionProps) {
  return (
    <section aria-label="Earnings" className="flex flex-col gap-1">
      <h3 className="font-semibold">Earnings</h3>
      <NextReport earnings={earnings} meta={meta} />
    </section>
  )
}

function NextReport({ earnings, meta }: EarningsSectionProps) {
  if (earnings === null) {
    return (
      <p className="text-muted-foreground">
        Earnings dates were not stored with this scan.
      </p>
    )
  }
  if (earnings.date === null || earnings.sessions === null) {
    return (
      <p>
        No date known.{" "}
        <span className="text-muted-foreground">
          A report may still be near: the calendar does not have every company.
        </span>
      </p>
    )
  }
  return (
    <p className="flex items-baseline gap-2">
      <span>
        Next report{" "}
        <time dateTime={earnings.date} className="font-medium tabular-nums">
          {formatSessionDate(earnings.date)}
        </time>
        , {formatSessionsAway(earnings.sessions)}
      </span>
      <SelectedRowContext value>
        <EarningsTag earnings={earnings} meta={meta} />
      </SelectedRowContext>
    </p>
  )
}
