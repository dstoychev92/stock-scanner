import { formatDate } from "@/lib/format"

/** A date that stays on one line. */
export function DateText({ date }: { date: string }) {
  return (
    <time dateTime={date} className="whitespace-nowrap tabular-nums">
      {formatDate(date)}
    </time>
  )
}
