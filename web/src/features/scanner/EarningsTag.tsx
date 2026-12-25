import type { Earnings, Meta } from "@/api/types"
import { WarningMark } from "@/components/SignBadge"
import { WARNING_COLORS } from "@/components/signTag"
import { formatSessionDate, formatSessionsAway } from "@/lib/format"
import { cn } from "@/lib/utils"

import { RowHint } from "./RowHint"

interface EarningsTagProps {
  earnings: Earnings | null
  meta: Meta
}

/** The flag of a stock that reports earnings soon, as a warning; nothing for all others. */
export function EarningsTag({ earnings, meta }: EarningsTagProps) {
  if (!earnings?.soon || earnings.date === null || earnings.sessions === null) {
    return null
  }
  const { id, name, description } = meta.earnings_flag
  const when = `${formatSessionDate(earnings.date)}, ${formatSessionsAway(earnings.sessions)}`
  return (
    <RowHint
      label={`${id}: ${name}, ${when}`}
      className={cn(
        WARNING_COLORS,
        "inline-flex shrink-0 items-center gap-0.5 px-1 text-[10px] leading-4 font-semibold"
      )}
      text={
        <>
          <p>
            <strong>{name}:</strong> {when}.
          </p>
          <p>{description}</p>
        </>
      }
    >
      <WarningMark />
      {id}
    </RowHint>
  )
}
