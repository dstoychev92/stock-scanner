import { type ColumnDef } from "@tanstack/react-table"
import { type ReactNode, type RefObject, useCallback, useMemo } from "react"

import type { ExcludedStock, Meta } from "@/api/types"
import { HeldTag } from "@/features/portfolio/HeldTag"
import { formatPrice } from "@/lib/format"

import { MoreButton } from "./MoreButton"
import { StockName } from "./StockName"
import { StockTable } from "./StockTable"
import { features } from "./tableFeatures"
import { UnrankedTags } from "./UnrankedTags"
import type { ScannerView } from "./view"

const BY_TICKER = [{ id: "ticker", desc: false }]

interface ExcludedTableProps {
  meta: Meta
  /** The stocks that match the filters. */
  rows: ExcludedStock[]
  view: ScannerView
  onChange: (change: Partial<ScannerView>) => void
  current: string | null
  onCurrent: (ticker: string) => void
  tableRef: RefObject<HTMLTableElement | null>
  empty: ReactNode
}

/** The stocks without a rating, and why they have none. A narrow table leaves out the sector. */
export function ExcludedTable({
  meta,
  rows,
  view,
  onChange,
  current,
  onCurrent,
  tableRef,
  empty,
}: ExcludedTableProps) {
  const onOpen = useCallback(
    (ticker: string) => {
      onChange({ selected: ticker, plan: null })
    },
    [onChange]
  )
  const columns = useMemo(() => excludedColumns(meta, onOpen), [meta, onOpen])
  return (
    <StockTable
      label="Excluded stocks"
      columns={columns}
      rows={rows}
      sorting={BY_TICKER}
      onOpen={onOpen}
      selected={view.selected}
      current={current}
      onCurrent={onCurrent}
      scrollKey={`${view.search}|${view.sector ?? ""}`}
      tableRef={tableRef}
      empty={empty}
    />
  )
}

function excludedColumns(
  meta: Meta,
  onOpen: (ticker: string) => void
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
        <StockName
          ticker={row.original.ticker}
          name={row.original.name}
          mark={
            <>
              <HeldTag ticker={row.original.ticker} />
              <UnrankedTags
                meta={meta}
                isOutsideList={row.original.outside_list}
              />
            </>
          }
        />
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
      meta: { className: "hidden w-42 @4xl:table-cell" },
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
      meta: { className: "w-72 @4xl:w-100" },
    },
    {
      id: "more",
      header: () => <span className="sr-only">Details</span>,
      cell: ({ row }) => (
        <MoreButton ticker={row.original.ticker} onOpen={onOpen} />
      ),
      meta: { className: "w-15 text-right" },
    },
  ]
}
