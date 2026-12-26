import type { ReactNode } from "react"
import { Link } from "react-router"

import { useLatestScan } from "@/api/queries"
import { SCANNER } from "@/app/sections"

interface ScannerLinkProps {
  ticker: string
  /** Shown for a stock that is not in the list. */
  otherwise?: ReactNode
}

/** Leads to the stock in the list of the latest scan, if it is there. */
export function ScannerLink({ ticker, otherwise = null }: ScannerLinkProps) {
  const { data: scan } = useLatestScan()
  const has = (rows: { ticker: string }[]) =>
    rows.some((row) => row.ticker === ticker)
  let search: Record<string, string>
  if (scan && has(scan.rows)) search = { stock: ticker }
  else if (scan && has(scan.excluded))
    search = { view: "excluded", stock: ticker }
  else return otherwise
  return (
    <Link
      to={{
        pathname: SCANNER.path,
        search: new URLSearchParams(search).toString(),
      }}
      className="shrink-0 underline underline-offset-2"
    >
      Open in the Scanner
    </Link>
  )
}
