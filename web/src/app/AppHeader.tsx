import { useLatestScan, useScanStatus } from "@/api/queries"
import type { Scan } from "@/api/types"
import { RunScanButton } from "@/components/RunScanButton"
import { formatLocalTime, formatSessionDate } from "@/lib/format"
import { cn } from "@/lib/utils"

import { CheckBox } from "./CheckBox"
import { MarketSummary } from "./MarketSummary"
import { ScanNotice } from "./ScanNotice"
import { ScanProgress } from "./ScanProgress"

/** On every page: the market conditions, the last scan and the search box. */
export function AppHeader() {
  const scan = useLatestScan()
  return (
    <header>
      <div className="flex items-center gap-3 border-b px-4 py-1.5 max-[1600px]:gap-2">
        {scan.data && (
          <>
            <MarketSummary market={scan.data.market} />
            <ScanDates scan={scan.data} />
          </>
        )}
        <div className="ml-auto flex min-w-0 items-center gap-3 max-[1600px]:gap-2">
          <ScanProgress />
          <div className="flex shrink-0 items-center gap-3 max-[1600px]:gap-2">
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
 * a running scan, first the time of the scan, which is also in the hint of the date. In the
 * narrowest window that is left out always. So the header stays on one row.
 */
function ScanDates({ scan }: { scan: Scan }) {
  const isRunning = useScanStatus().data?.state === "running"
  return (
    <p
      className={cn(
        "flex shrink-0 gap-3 text-muted-foreground max-[1600px]:gap-2",
        isRunning && "max-[1750px]:hidden"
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
      <span
        title="In your time zone"
        className={isRunning ? "max-[1950px]:hidden" : "max-[1450px]:hidden"}
      >
        Scanned{" "}
        <time
          dateTime={scan.created_at}
          className="text-foreground tabular-nums"
        >
          {formatLocalTime(scan.created_at)}
        </time>
        <span className="max-[1600px]:hidden"> (your time)</span>
      </span>
    </p>
  )
}
