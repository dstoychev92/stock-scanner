import { type ColumnDef } from "@tanstack/react-table"
import { type ReactNode, type RefObject, useMemo } from "react"

import type { Meta, Scan, ScanRow } from "@/api/types"
import { formatPrice } from "@/lib/format"

import { RatingWithChange } from "./RatingWithChange"
import { SignalTags } from "./SignalTags"
import { StockName } from "./StockName"
import { StockTable } from "./StockTable"
import { features } from "./tableFeatures"
import { rankedBy, type ScannerView, sortedBy } from "./view"

interface RatedTableProps {
  scan: Scan
  meta: Meta
  /** The stocks that match the filters. */
  rows: ScanRow[]
  view: ScannerView
  onChange: (change: Partial<ScannerView>) => void
  lastSelected: string | null
  tableRef: RefObject<HTMLTableElement | null>
  empty: ReactNode
}

/** The rated stocks in the chosen order. A narrow table leaves out some columns. */
export function RatedTable({
  scan,
  meta,
  rows,
  view,
  onChange,
  lastSelected,
  tableRef,
  empty,
}: RatedTableProps) {
  const { rankBy, sortBy, descending } = view
  const columns = useMemo(
    () => ratedColumns(meta, rankBy, scan.change_sessions),
    [meta, rankBy, scan.change_sessions]
  )
  const sorting = useMemo(
    () => [
      { id: sortBy === "rating" ? rankBy : sortBy, desc: descending },
      // Equal values are ordered by ticker, whatever the direction.
      ...(sortBy === "ticker" ? [] : [{ id: "ticker", desc: false }]),
    ],
    [rankBy, sortBy, descending]
  )
  return (
    <StockTable
      label="Rated stocks"
      columns={columns}
      rows={rows}
      sorting={sorting}
      onSort={(id) => {
        const variant = meta.variants.find((entry) => entry.id === id)
        if (variant) onChange(rankedBy(view, variant.id))
        else if (id === "ticker" || id === "sector" || id === "close") {
          onChange(sortedBy(view, id))
        }
      }}
      onSelect={(ticker) => {
        onChange({ selected: ticker })
      }}
      selected={view.selected}
      lastSelected={lastSelected}
      scrollKey={JSON.stringify({ ...view, selected: null })}
      tableRef={tableRef}
      empty={empty}
    />
  )
}

function ratedColumns(
  meta: Meta,
  rankBy: ScannerView["rankBy"],
  sessions: number
): ColumnDef<typeof features, ScanRow>[] {
  return [
    {
      id: "rank",
      header: "Rank",
      accessorFn: (row) => row.ratings[rankBy].rank,
      cell: ({ row }) => row.original.ratings[rankBy].rank,
      meta: {
        className: "w-13 text-right text-muted-foreground tabular-nums",
      },
    },
    {
      id: "ticker",
      header: "Ticker",
      accessorKey: "ticker",
      sortFn: "text",
      cell: ({ row }) => (
        <StockName ticker={row.original.ticker} name={row.original.name} />
      ),
      meta: { className: "", sortBy: "ticker" },
    },
    {
      id: "sector",
      header: "Sector",
      accessorKey: "sector",
      sortFn: "text",
      cell: ({ row }) => (
        <div className="truncate" title={row.original.sector}>
          {row.original.sector}
        </div>
      ),
      meta: {
        className: "hidden w-28 @2xl:table-cell @5xl:w-48",
        sortBy: "sector",
      },
    },
    {
      id: "close",
      header: "Close",
      accessorKey: "close",
      sortFn: "basic",
      cell: ({ row }) => formatPrice(row.original.close),
      meta: {
        className: "hidden w-19 text-right tabular-nums @md:table-cell",
        sortBy: "close",
      },
    },
    ...meta.variants.map(
      ({ id, name }): ColumnDef<typeof features, ScanRow> => ({
        id,
        header: () => (
          <span className="leading-4 whitespace-nowrap">
            {name}
            <span className="block text-[11px] font-normal text-muted-foreground @max-md:hidden">
              {sessions}-session change
            </span>
          </span>
        ),
        // The ranks are in the order of the ratings and equal for equal ratings.
        accessorFn: (row) => -row.ratings[id].rank,
        sortFn: "basic",
        cell: ({ row }) => (
          <RatingWithChange
            label={name}
            rating={row.original.ratings[id]}
            sessions={sessions}
          />
        ),
        meta: { className: "w-22 @md:w-32", sortBy: "rating" },
      })
    ),
    {
      id: "signals",
      header: "Signals",
      cell: ({ row }) => (
        <SignalTags signals={meta.signals} active={row.original.signals} />
      ),
      meta: { className: "hidden w-44 @xl:table-cell @5xl:w-64" },
    },
  ]
}
