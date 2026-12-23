import { NavLink } from "react-router"

import { useLatestScan } from "@/api/queries"
import { RunScanButton } from "@/components/RunScanButton"
import { formatLocalTime, formatSessionDate } from "@/lib/format"
import { cn } from "@/lib/utils"

import { MarketSummary } from "./MarketSummary"
import { ScanNotice } from "./ScanNotice"
import { ScanProgress } from "./ScanProgress"
import { SECTIONS } from "./sections"

/** On every page: the sections, the market conditions and the state of the last scan. */
export function AppHeader() {
  const scan = useLatestScan()
  return (
    <header>
      <div className="flex flex-wrap items-center gap-x-6 gap-y-1 border-b px-4 py-1.5">
        <h1 className="text-sm font-semibold">Stock scanner</h1>
        <nav aria-label="Sections" className="flex gap-1">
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
        <div className="ml-auto flex flex-wrap items-center gap-3">
          <ScanProgress />
          <RunScanButton />
        </div>
      </div>
      {scan.data && (
        <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-1 border-b px-4 py-1.5">
          <MarketSummary market={scan.data.market} />
          <p className="flex flex-wrap gap-x-4 text-muted-foreground">
            <span>
              Prices of{" "}
              <time
                dateTime={scan.data.scan_date}
                className="text-foreground tabular-nums"
              >
                {formatSessionDate(scan.data.scan_date)}
              </time>
            </span>
            <span>
              Scanned{" "}
              <time
                dateTime={scan.data.created_at}
                className="text-foreground tabular-nums"
              >
                {formatLocalTime(scan.data.created_at)}
              </time>{" "}
              (your time)
            </span>
          </p>
        </div>
      )}
      <ScanNotice />
    </header>
  )
}
