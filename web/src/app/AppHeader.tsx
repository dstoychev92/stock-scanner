import { NavLink } from "react-router"

import { useLatestScan } from "@/api/queries"
import type { Scan } from "@/api/types"
import { RunScanButton } from "@/components/RunScanButton"
import { formatLocalTime, formatSessionDate } from "@/lib/format"
import { useMediaQuery, WIDE_WINDOW } from "@/lib/useMediaQuery"
import { cn } from "@/lib/utils"

import { MarketSummary } from "./MarketSummary"
import { ScanNotice } from "./ScanNotice"
import { ScanProgress } from "./ScanProgress"
import { SECTIONS } from "./sections"

/**
 * On every page: the sections, the market conditions and the state of the last scan.
 * One row in a wide window, else two.
 */
export function AppHeader() {
  const scan = useLatestScan()
  const isWide = useMediaQuery(WIDE_WINDOW)
  const scanFacts = scan.data && (
    <>
      <MarketSummary market={scan.data.market} />
      <ScanDates scan={scan.data} />
    </>
  )
  return (
    <header>
      <div
        className={cn(
          "flex items-center gap-x-4 gap-y-1 border-b px-4 py-1.5",
          !isWide && "flex-wrap"
        )}
      >
        <h1 className="shrink-0 text-sm font-semibold">Stock scanner</h1>
        <nav aria-label="Sections" className="flex shrink-0 gap-1">
          {SECTIONS.map(({ path, name }) => (
            <NavLink
              key={path}
              to={path}
              className={({ isActive }) =>
                cn(
                  "rounded-sm px-2 py-0.5 text-muted-foreground hover:text-foreground",
                  isActive && "bg-muted font-medium text-foreground"
                )
              }
            >
              {name}
            </NavLink>
          ))}
        </nav>
        {isWide && scanFacts}
        <div className="ml-auto flex shrink-0 items-center gap-3">
          <ScanProgress />
          <RunScanButton />
        </div>
      </div>
      {!isWide && scanFacts && (
        <div className="flex flex-wrap items-center gap-x-6 gap-y-1 border-b px-4 py-1.5">
          {scanFacts}
        </div>
      )}
      <ScanNotice />
    </header>
  )
}

/** The session that the prices are of, and when the scan ran. */
function ScanDates({ scan }: { scan: Scan }) {
  return (
    <p className="flex flex-wrap gap-x-4 text-muted-foreground min-[1100px]:shrink-0">
      <span>
        Prices of{" "}
        <time
          dateTime={scan.scan_date}
          className="text-foreground tabular-nums"
        >
          {formatSessionDate(scan.scan_date)}
        </time>
      </span>
      <span>
        Scanned{" "}
        <time
          dateTime={scan.created_at}
          className="text-foreground tabular-nums"
        >
          {formatLocalTime(scan.created_at)}
        </time>{" "}
        (your time)
      </span>
    </p>
  )
}
