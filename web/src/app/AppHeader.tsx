import { useLatestScan, useScanStatus } from "@/api/queries"
import type { Scan } from "@/api/types"
import { RunScanButton } from "@/components/RunScanButton"
import { formatLocalTime, formatSessionDate } from "@/lib/format"
import { cn } from "@/lib/utils"

import { CheckBox } from "./CheckBox"
import { HIDDEN_WITHOUT_ROOM, TIME_ZONE_WITHOUT_ROOM } from "./headerRoom"
import { MarketSummary } from "./MarketSummary"
import { ScanNotice } from "./ScanNotice"
import { ScanProgress } from "./ScanProgress"

/** On every page: the market conditions, the last scan and the search box. */
export function AppHeader() {
  const scan = useLatestScan()
  return (
    <header className="@container/header">
      <div className="flex items-center gap-2 border-b px-4 py-1.5">
        {scan.data && (
          <>
            <MarketSummary market={scan.data.market} />
            <ScanDates scan={scan.data} />
          </>
        )}
        <div className="ml-auto flex min-w-0 items-center gap-2">
          <ScanProgress />
          <div className="flex shrink-0 items-center gap-2">
            <CheckBox />
            <RunScanButton />
          </div>
        </div>
      </div>
      <ScanNotice />
    </header>
  )
}

/**
 * The session that the prices are of, and when the scan ran. They make room for the progress of
 * a running scan, first the time of the scan, which is also in the hint of the date.
 */
function ScanDates({ scan }: { scan: Scan }) {
  const isRunning = useScanStatus().data?.state === "running"
  const hidden = HIDDEN_WITHOUT_ROOM[isRunning ? "running" : "idle"]
  return (
    <p
      className={cn(
        "flex shrink-0 gap-2 text-xs text-muted-foreground",
        hidden.pricesDate
      )}
    >
      <span title={`Scanned ${formatLocalTime(scan.created_at)} (your time)`}>
        Prices of{" "}
        <time
          dateTime={scan.scan_date}
          className="text-foreground tabular-nums"
        >
          {formatSessionDate(scan.scan_date)}
        </time>
      </span>
      <span title="In your time zone" className={hidden.scanTime}>
        Scanned{" "}
        <time
          dateTime={scan.created_at}
          className="text-foreground tabular-nums"
        >
          {formatLocalTime(scan.created_at)}
        </time>
        <span className={TIME_ZONE_WITHOUT_ROOM}> (your time)</span>
      </span>
    </p>
  )
}
