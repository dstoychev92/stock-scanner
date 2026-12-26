import { useDecideSplit } from "@/api/queries"
import type { Split } from "@/api/types"
import { MARK_TAG } from "@/components/markTag"

import { DateText } from "./DateText"

/** The splits of a stock, each with a switch for whether it counts. */
export function SplitList({
  ticker,
  splits,
}: {
  ticker: string
  splits: Split[]
}) {
  return (
    <ul aria-label={`Splits of ${ticker}`} className="divide-y border-y">
      {splits.map((split) => (
        <SplitLine key={split.date} ticker={ticker} split={split} />
      ))}
    </ul>
  )
}

function SplitLine({ ticker, split }: { ticker: string; split: Split }) {
  const { date, applied, is_waiting: isWaiting } = split
  const decide = useDecideSplit()
  return (
    <li className="flex flex-col gap-0.5 py-1.5">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
        <span className="font-medium tabular-nums">
          <DateText date={date} />, {split.ratio_text}
        </span>
        <label className="flex cursor-pointer items-center gap-1.5">
          <input
            type="checkbox"
            role="switch"
            aria-label={`Split of ${date} applied`}
            checked={applied}
            disabled={decide.isPending}
            onChange={(event) => {
              decide.mutate({ ticker, date, applied: event.target.checked })
            }}
            className="size-3.5 accent-foreground"
          />
          Applied to my shares
        </label>
        {isWaiting ? (
          <span className={MARK_TAG}>WAITS FOR YOU</span>
        ) : (
          <span className="text-xs text-muted-foreground">
            {split.decided_by_user ? "your decision" : "the default"}
          </span>
        )}
      </div>
      <p className="max-w-4xl">{split.sentence}</p>
      {decide.error && (
        <p role="alert" className="border-l-4 border-destructive py-0.5 pl-3">
          {decide.error.message}
        </p>
      )}
    </li>
  )
}
