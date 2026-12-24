import type { Check, Meta } from "@/api/types"
import {
  formatLocalTime,
  formatPrice,
  formatReturn,
  formatSessionDate,
} from "@/lib/format"

/** From when the data of a check is, the latest price, and what was skipped or failed. */
export function CheckData({ check, meta }: { check: Check; meta: Meta }) {
  const { prices, market, statistics } = meta.check
  return (
    <div className="flex flex-col gap-1">
      <ul
        aria-label="Dates of the data"
        className="flex flex-wrap gap-x-5 text-muted-foreground"
      >
        <li>
          {prices}: close of <SessionDate date={check.as_of} />,{" "}
          <span className="font-medium text-foreground tabular-nums">
            {formatPrice(check.close)}
          </span>
        </li>
        <li>
          {market}: <SessionDate date={check.market_date} />
        </li>
        <li>
          {statistics}: <SessionDate date={check.backtest_date} />
        </li>
        <li>{check.news_text}</li>
      </ul>
      <LatestPrice check={check} meta={meta} />
      {check.notices.length > 0 && (
        <ul aria-label="Notices">
          {check.notices.map((notice) => (
            <li key={notice}>{notice}</li>
          ))}
        </ul>
      )}
    </div>
  )
}

function SessionDate({ date }: { date: string }) {
  return (
    <time dateTime={date} className="text-foreground tabular-nums">
      {formatSessionDate(date)}
    </time>
  )
}

function LatestPrice({ check, meta }: { check: Check; meta: Meta }) {
  const { latest_price: latest } = check
  if (latest === null) return null
  return (
    <p className="text-muted-foreground">
      Latest price{" "}
      <span className="font-medium text-foreground tabular-nums">
        {formatPrice(latest.price)}
      </span>{" "}
      from{" "}
      <time dateTime={latest.time} className="text-foreground tabular-nums">
        {formatLocalTime(latest.time)}
      </time>{" "}
      (your time)
      {latest.change !== null && (
        <>
          ,{" "}
          <span className="font-medium text-foreground tabular-nums">
            {formatReturn(latest.change)}
          </span>{" "}
          since the close
        </>
      )}
      . {meta.check.quote_note}
    </p>
  )
}
