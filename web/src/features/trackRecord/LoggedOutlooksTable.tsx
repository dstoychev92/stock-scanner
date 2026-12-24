import { useMemo } from "react"
import { Link } from "react-router"

import { useLatestScan, useLoggedOutlooks } from "@/api/queries"
import type { LoggedOutlook } from "@/api/types"
import { SCANNER } from "@/app/sections"
import { LogSourceTag } from "@/components/LogSourceTag"
import { NotCountedTag } from "@/components/NotCountedTag"
import { OutlookBaseRate } from "@/components/OutlookBaseRate"
import {
  formatCount,
  formatLocalTime,
  formatReturn,
  formatSessionDate,
} from "@/lib/format"
import { cn } from "@/lib/utils"

const HEADINGS = [
  "Scan date",
  "Stock",
  "Written by",
  "Outlook",
  "Base rate",
  "Decided on",
  "Result",
  "Logged",
]
const CELL = "border-b px-2 py-1 text-left align-baseline"

/** The newest logged outlooks and how they ended. It scrolls by itself. */
export function LoggedOutlooksTable({ label }: { label: string }) {
  const { data: outlooks, error } = useLoggedOutlooks()
  const { data: scan } = useLatestScan()
  const rated = useMemo(
    () => new Set(scan?.rows.map(({ ticker }) => ticker)),
    [scan]
  )
  if (error) {
    return (
      <p role="alert" className="text-muted-foreground">
        The logged outlooks could not be loaded. {error.message}
      </p>
    )
  }
  if (!outlooks) {
    return <p className="text-muted-foreground">Loading the outlooks…</p>
  }
  const { items, total, empty } = outlooks
  if (empty !== null) {
    return <p className="border-l-4 py-0.5 pl-3">{empty}</p>
  }
  return (
    <>
      <div className="relative max-h-120 max-w-full overflow-auto border-y">
        <table aria-label={label} className="border-separate border-spacing-0">
          <thead>
            <tr>
              {HEADINGS.map((heading) => (
                <th
                  key={heading}
                  scope="col"
                  className={cn(
                    CELL,
                    "sticky top-0 z-10 bg-background font-medium whitespace-nowrap"
                  )}
                >
                  {heading}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {items.map((item) => (
              <Row
                key={item.id}
                item={item}
                isInScan={rated.has(item.ticker)}
              />
            ))}
          </tbody>
        </table>
      </div>
      {items.length < total && (
        <p className="text-xs text-muted-foreground">
          The newest {formatCount(items.length)} of {formatCount(total)}{" "}
          outlooks.
        </p>
      )}
    </>
  )
}

function Row({ item, isInScan }: { item: LoggedOutlook; isInScan: boolean }) {
  const { ticker, not_counted: notCounted } = item
  return (
    <tr>
      <td className={cn(CELL, "whitespace-nowrap tabular-nums")}>
        <time dateTime={item.scan_date}>
          {formatSessionDate(item.scan_date)}
        </time>
      </td>
      <td
        className={cn(CELL, "max-w-42 truncate min-[1500px]:max-w-60")}
        title={item.name}
      >
        {isInScan ? (
          <Link
            to={{
              pathname: SCANNER.path,
              search: new URLSearchParams({ stock: ticker }).toString(),
            }}
            className="font-medium underline underline-offset-2"
          >
            {ticker}
          </Link>
        ) : (
          <span className="font-medium">{ticker}</span>
        )}{" "}
        <span className="text-muted-foreground">{item.name}</span>
      </td>
      <td className={CELL}>
        <span className="flex items-center gap-x-1.5 max-[1500px]:flex-wrap min-[1500px]:whitespace-nowrap">
          {item.model}
          <LogSourceTag source={item.source} />
          {notCounted && <NotCountedTag notCounted={notCounted} />}
        </span>
      </td>
      <td
        className={cn(
          CELL,
          "min-w-60 tabular-nums min-[1500px]:whitespace-nowrap"
        )}
      >
        {item.outlook.sentence}
      </td>
      <td className={cn(CELL, "whitespace-nowrap")}>
        <OutlookBaseRate outlook={item.outlook} />
      </td>
      <td className={cn(CELL, "whitespace-nowrap tabular-nums")}>
        <time dateTime={item.decided_on}>
          {formatSessionDate(item.decided_on)}
        </time>
      </td>
      <td
        className={cn(
          CELL,
          "tabular-nums",
          item.price_return === null && "text-muted-foreground",
          // Only the reason why it stays unknown is long.
          item.state !== "unavailable" && "min-[1500px]:whitespace-nowrap"
        )}
      >
        {item.result}
        {item.price_return !== null && `, ${formatReturn(item.price_return)}`}
      </td>
      <td
        className={cn(
          CELL,
          "text-xs whitespace-nowrap text-muted-foreground tabular-nums"
        )}
      >
        <time dateTime={item.logged_at}>{formatLocalTime(item.logged_at)}</time>
      </td>
    </tr>
  )
}
