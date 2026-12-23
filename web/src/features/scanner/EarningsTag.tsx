import type { Earnings, Meta } from "@/api/types"
import { formatSessionDate, formatSessionsAway } from "@/lib/format"

import { RowHint } from "./RowHint"

interface EarningsTagProps {
  earnings: Earnings | null
  meta: Meta
}

/** The flag of a stock that reports earnings soon; nothing for all others. */
export function EarningsTag({ earnings, meta }: EarningsTagProps) {
  if (!earnings?.soon || earnings.date === null || earnings.sessions === null) {
    return null
  }
  const { id, name, description } = meta.earnings_flag
  const when = `${formatSessionDate(earnings.date)}, ${formatSessionsAway(earnings.sessions)}`
  return (
    <RowHint
      label={`${id}: ${name}, ${when}`}
      className="shrink-0 border border-foreground/60 px-1 text-[10px] leading-3.5 font-semibold"
      text={
        <>
          <p>
            <strong>{name}:</strong> {when}.
          </p>
          <p>{description}</p>
        </>
      }
    >
      {id}
    </RowHint>
  )
}
