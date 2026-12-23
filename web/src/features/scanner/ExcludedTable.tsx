import { type ColumnDef } from "@tanstack/react-table"
import { type ReactNode, useMemo } from "react"

import type { ExcludedStock, Meta } from "@/api/types"
import { formatPrice } from "@/lib/format"

import { StockName } from "./StockName"
import { StockTable } from "./StockTable"
import { features } from "./tableFeatures"

const BY_TICKER = [{ id: "ticker", desc: false }]

interface ExcludedTableProps {
  meta: Meta
  /** The stocks that match the filters. */
  rows: ExcludedStock[]
  /** The table goes back to its top when this changes. */
  scrollKey: string
  empty: ReactNode
}

/** The stocks without a rating, and why they have none. */
export function ExcludedTable({
  meta,
  rows,
  scrollKey,
  empty,
}: ExcludedTableProps) {
  const columns = useMemo(() => excludedColumns(meta), [meta])
  return (
    <StockTable
      label="Excluded stocks"
      columns={columns}
      rows={rows}
      sorting={BY_TICKER}
      scrollKey={scrollKey}
      empty={empty}
    />
  )
}

function excludedColumns(
  meta: Meta
): ColumnDef<typeof features, ExcludedStock>[] {
  const reasonNames = new Map(
    meta.exclusion_reasons.map(({ id, name }) => [id, name])
  )
  return [
    {
      id: "ticker",
      header: "Ticker",
      accessorKey: "ticker",
      sortFn: "text",
      cell: ({ row }) => (
        <StockName ticker={row.original.ticker} name={row.original.name} />
      ),
      // See the same column of `RatedTable`.
      meta: { className: "@6xl:w-80" },
    },
    {
      id: "sector",
      header: "Sector",
      cell: ({ row }) => (
        <div className="truncate" title={row.original.sector}>
          {row.original.sector}
        </div>
      ),
      meta: { className: "w-42" },
    },
    {
      id: "close",
      header: "Close",
      cell: ({ row }) => formatPrice(row.original.close),
      meta: { className: "w-20 text-right tabular-nums" },
    },
    {
      id: "reasons",
      header: "Reasons",
      cell: ({ row }) => {
        const names = row.original.reasons
          .map((id) => reasonNames.get(id) ?? id)
          .join(", ")
        return (
          <div className="truncate" title={names}>
            {names}
          </div>
        )
      },
      meta: { className: "w-100" },
    },
  ]
}
