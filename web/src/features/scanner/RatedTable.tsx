import { type ColumnDef } from "@tanstack/react-table"
import { type ReactNode, type RefObject, useMemo } from "react"

import type { ListOrder, Meta, Scan, ScanRow } from "@/api/types"
import { RatingChip } from "@/components/RatingChip"
import { DASH, formatPrice } from "@/lib/format"
import { cn } from "@/lib/utils"

import { EarningsTag } from "./EarningsTag"
import { ExplanationTag } from "./ExplanationTag"
import { MoreButton } from "./MoreButton"
import { RatingWithChange } from "./RatingWithChange"
import { SignalTags } from "./SignalTags"
import { StockName } from "./StockName"
import { StockTable } from "./StockTable"
import { positionIn, rankBy as rankOf } from "./filterStocks"
import { features } from "./tableFeatures"
import { isSortColumn, rankedBy, type ScannerView, sortedBy } from "./view"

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

/**
 * The rated stocks in the chosen order. A narrow table leaves out the sector,
 * then the signals, then the ratings that it is not ranked by.
 */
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
      // Equal values of the other columns are ordered by ticker, whatever the direction.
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
        const order = meta.orders.find((entry) => entry.id === id)
        if (order) onChange(rankedBy(view, order.id))
        else if (isSortColumn(id)) {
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
      accessorFn: (row) => rankOf(row, rankBy),
      cell: ({ row }) => rankOf(row.original, rankBy),
      meta: {
        className: "w-11 text-right text-muted-foreground tabular-nums",
      },
    },
    {
      id: "ticker",
      header: "Ticker",
      accessorKey: "ticker",
      sortFn: "text",
      cell: ({ row }) => (
        <StockName
          ticker={row.original.ticker}
          name={row.original.name}
          flags={
            <>
              <EarningsTag earnings={row.original.earnings} meta={meta} />
              <ExplanationTag row={row.original} meta={meta} />
            </>
          }
        />
      ),
      // Takes what the others leave. In a table with more room than the names need, all
      // columns have a width and share the rest in proportion.
      meta: { className: "@7xl:w-64", sortBy: "ticker" },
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
        className: "hidden w-41 @7xl:table-cell",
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
        className: "w-17 text-right tabular-nums",
        sortBy: "close",
      },
    },
    {
      id: "best" satisfies ListOrder,
      header: () => (
        <span title={meta.best_strategy.description}>
          {meta.best_strategy.name}
        </span>
      ),
      accessorFn: (row) => -positionIn(row, "best"),
      sortFn: "basic",
      cell: ({ row }) => <BestStrategy row={row.original} meta={meta} />,
      meta: { className: "w-35", sortBy: "rating", note: "its rating" },
    },
    ...meta.strategies.map(
      ({ id, name }): ColumnDef<typeof features, ScanRow> => ({
        id,
        header: () => (
          <span
            title={`${name} rating, and its change over ${sessions} sessions`}
          >
            {name}
          </span>
        ),
        // The position also decides between equal ratings.
        accessorFn: (row) => -positionIn(row, id),
        sortFn: "basic",
        cell: ({ row }) => (
          <RatingWithChange
            label={name}
            rating={row.original.ratings[id]}
            sessions={sessions}
            meta={meta}
            noQualityReason={row.original.no_quality_reason}
          />
        ),
        meta: {
          // A narrow table has only the one that it is ranked by.
          className: cn("w-27", id !== rankBy && "hidden @4xl:table-cell"),
          sortBy: "rating",
          note: "rating, change",
        },
      })
    ),
    {
      id: "quality",
      header: () => (
        <span title={meta.quality.description}>{meta.quality.name}</span>
      ),
      accessorFn: (row) => row.quality?.rating ?? undefined,
      sortFn: "basic",
      // In both directions: they are not the worst, they are unknown.
      sortUndefined: "last",
      cell: ({ row }) => <QualityCell row={row.original} meta={meta} />,
      meta: { className: "w-18", sortBy: "quality", note: "figures" },
    },
    {
      id: "signals",
      header: "Signals",
      cell: ({ row }) => (
        <SignalTags signals={meta.signals} active={row.original.signals} />
      ),
      meta: { className: "hidden w-52 @6xl:table-cell" },
    },
    {
      id: "more",
      header: () => <span className="sr-only">Details</span>,
      cell: ({ row }) => <MoreButton ticker={row.original.ticker} />,
      meta: { className: "w-15 text-right" },
    },
  ]
}

/** The strategy that fits a stock best with its rating; a dash if none does. */
function BestStrategy({ row, meta }: { row: ScanRow; meta: Meta }) {
  const { strategy, rating, color } = row.best
  const name = meta.strategies.find(({ id }) => id === strategy)?.name
  if (name === undefined) {
    return (
      <span
        role="img"
        aria-label={meta.best_strategy.none}
        title={meta.best_strategy.none}
        className="text-muted-foreground"
      >
        {DASH}
      </span>
    )
  }
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className="w-22 whitespace-nowrap">{name}</span>
      <RatingChip label={`Best: ${name}`} value={rating} color={color} />
    </span>
  )
}

/** The quality rating and how many figures it is made of; a dash without any. */
function QualityCell({ row, meta }: { row: ScanRow; meta: Meta }) {
  const { quality } = row
  if (quality?.rating == null) {
    return (
      <span
        role="img"
        aria-label={`${meta.quality.name}: not available`}
        title={row.no_quality_reason ?? undefined}
        className="inline-block w-8 text-center text-muted-foreground"
      >
        {DASH}
      </span>
    )
  }
  const { available, total } = quality
  return (
    <span className="inline-flex items-center gap-1.5">
      <RatingChip
        label={meta.quality.name}
        value={quality.rating}
        color={quality.color}
      />
      <span
        title={`${available} of ${total} figures available`}
        className="text-xs text-muted-foreground tabular-nums"
      >
        {available}/{total}
      </span>
    </span>
  )
}
