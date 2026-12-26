import { NavLink } from "react-router"

import { useLatestScan, useScanStatus } from "@/api/queries"
import type { Scan } from "@/api/types"
import { RunScanButton } from "@/components/RunScanButton"
import { formatLocalTime, formatSessionDate } from "@/lib/format"
import { cn } from "@/lib/utils"

import { CheckBox } from "./CheckBox"
import { MarketSummary } from "./MarketSummary"
import { ScanNotice } from "./ScanNotice"
import { ScanProgress } from "./ScanProgress"
import { SECTIONS } from "./sections"

/** On every page: the sections, the market conditions, the last scan and the search box. */
export function AppHeader() {
  const scan = useLatestScan()
  return (
    <header>
      <div className="flex items-center gap-3 border-b px-4 py-1.5 max-[1400px]:gap-2">
        <h1 className="shrink-0 text-sm font-semibold">Stock scanner</h1>
        <nav
          aria-label="Sections"
          className="flex shrink-0 gap-1 max-[1400px]:gap-0"
        >
          {SECTIONS.map(({ path, name }) => (
            <NavLink
              key={path}
              to={path}
              className={({ isActive }) =>
                cn(
                  "rounded-sm px-2 py-0.5 text-muted-foreground hover:text-foreground max-[1400px]:px-1.5",
                  isActive && "bg-muted font-medium text-foreground"
                )
              }
            >
              {name}
            </NavLink>
          ))}
        </nav>
        {scan.data && (
          <>
            <MarketSummary market={scan.data.market} />
            <ScanDates scan={scan.data} />
          </>
        )}
        <div className="ml-auto flex shrink-0 items-center gap-3 max-[1400px]:gap-2">
          <ScanProgress />
          <CheckBox />
          <RunScanButton />
        </div>
      </div>
      <ScanNotice />
    </header>
  )
}

/**
 * The session that the prices are of, and when the scan ran. They make room for the progress of
 * a running scan: the header stays on one row.
 */
function ScanDates({ scan }: { scan: Scan }) {
  const isRunning = useScanStatus().data?.state === "running"
  return (
    <p className="flex shrink-0 gap-3 text-muted-foreground max-[1400px]:gap-2">
      <span>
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
        className={cn(isRunning && "max-[1400px]:hidden")}
      >
        Scanned{" "}
        <time
          dateTime={scan.created_at}
          className="text-foreground tabular-nums"
        >
          {formatLocalTime(scan.created_at)}
        </time>
        <span
          className={isRunning ? "max-[1800px]:hidden" : "max-[1400px]:hidden"}
        >
          {" "}
          (your time)
        </span>
      </span>
    </p>
  )
}
