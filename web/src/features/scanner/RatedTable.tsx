import { type ColumnDef } from "@tanstack/react-table"
import { type ReactNode, type RefObject, useCallback, useMemo } from "react"

import type { Meta, Scan, ScanRow, Strategy } from "@/api/types"
import { RatingChip } from "@/components/RatingChip"
import { HeldTag } from "@/features/portfolio/HeldTag"
import { RowBuyButton } from "@/features/portfolio/record/RowBuyButton"
import { DASH, formatPrice } from "@/lib/format"

import { EarningsTag } from "./EarningsTag"
import { ExpandButton } from "./ExpandButton"
import { ExpandedRow } from "./ExpandedRow"
import { ExplanationTag } from "./ExplanationTag"
import { MoreButton } from "./MoreButton"
import { SignalTags } from "./SignalTags"
import { StockName } from "./StockName"
import { StockTable } from "./StockTable"
import { StrategyCell } from "./StrategyCell"
import { UnrankedTags } from "./UnrankedTags"
import { positionIn, rankBy as rankOf } from "./filterStocks"
import { features } from "./tableFeatures"
import {
  isSortColumn,
  rankedBy,
  type ScannerView,
  sortedBy,
  toggled,
} from "./view"

interface RatedTableProps {
  scan: Scan
  meta: Meta
  /** The stocks that match the filters. */
  rows: ScanRow[]
  view: ScannerView
  onChange: (change: Partial<ScannerView>) => void
  current: string | null
  onCurrent: (ticker: string) => void
  /** Opens the details of a stock at the plan of a strategy. */
  onOpenPlan: (ticker: string, strategy: Strategy) => void
  tableRef: RefObject<HTMLTableElement | null>
  empty: ReactNode
}

/**
 * The rated stocks in the chosen order, with the one rating that it goes by. A row expands to
 * show all of them. A narrow table leaves out the sector, then the signals.
 */
export function RatedTable({
  scan,
  meta,
  rows,
  view,
  onChange,
  current,
  onCurrent,
  onOpenPlan,
  tableRef,
  empty,
}: RatedTableProps) {
  const { rankBy, sortBy, descending } = view
  const onOpen = useCallback(
    (ticker: string) => {
      onChange({ selected: ticker, plan: null })
    },
    [onChange]
  )
  const columns = useMemo(
    () => ratedColumns(meta, rankBy, onOpen),
    [meta, rankBy, onOpen]
  )
  const expansion = useMemo(
    () => ({
      expanded: new Set(view.expanded),
      onToggle: (ticker: string) => {
        onChange(toggled(view, ticker))
      },
      render: (row: ScanRow) => (
        <ExpandedRow
          row={row}
          scan={scan}
          meta={meta}
          onOpenPlan={(strategy) => {
            onOpenPlan(row.ticker, strategy)
          }}
        />
      ),
    }),
    [view, onChange, onOpenPlan, scan, meta]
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
      onOpen={onOpen}
      expansion={expansion}
      selected={view.selected}
      current={current}
      onCurrent={onCurrent}
      scrollKey={JSON.stringify({
        ...view,
        selected: null,
        plan: null,
        expanded: null,
      })}
      tableRef={tableRef}
      empty={empty}
    />
  )
}

function ratedColumns(
  meta: Meta,
  rankBy: ScannerView["rankBy"],
  onOpen: (ticker: string) => void
): ColumnDef<typeof features, ScanRow>[] {
  const shown =
    rankBy === "best"
      ? meta.best_strategy
      : meta.strategies.find(({ id }) => id === rankBy)
  return [
    {
      id: "rank",
      header: "Rank",
      accessorFn: (row) => rankOf(row, rankBy),
      cell: ({ row }) => (
        <span className="flex items-center justify-between">
          <ExpandButton ticker={row.original.ticker} />
          {rankOf(row.original, rankBy) ?? DASH}
        </span>
      ),
      meta: {
        className: "w-18 text-right text-muted-foreground tabular-nums",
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
          mark={
            <>
              <HeldTag ticker={row.original.ticker} />
              {row.original.unranked && (
                <UnrankedTags
                  meta={meta}
                  isOutsideList={row.original.unranked.outside_list}
                  failedFilters={row.original.unranked.failed_filters}
                />
              )}
            </>
          }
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
      // The order that the list is ranked by: a click on the header turns it around.
      id: rankBy,
      header: () => <span title={shown?.description}>{shown?.name}</span>,
      // The position also decides between equal ratings.
      accessorFn: (row) => -positionIn(row, rankBy),
      sortFn: "basic",
      cell: ({ row }) => (
        <StrategyCell row={row.original} order={rankBy} meta={meta} />
      ),
      meta: {
        className: "w-48 @4xl:w-88",
        sortBy: "rating",
        note: rankBy === "best" ? "that fits best, its rating" : "its rating",
      },
    },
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
      cell: ({ row }) => <SignsCell row={row.original} meta={meta} />,
      meta: { className: "hidden w-52 @6xl:table-cell" },
    },
    {
      id: "more",
      header: () => <span className="sr-only">Purchase and details</span>,
      cell: ({ row }) => (
        <span className="flex justify-end gap-1">
          <RowBuyButton ticker={row.original.ticker} />
          <MoreButton ticker={row.original.ticker} onOpen={onOpen} />
        </span>
      ),
      meta: { className: "w-26" },
    },
  ]
}

/** The active signs, the good ones first; a dash without any. */
function SignsCell({ row, meta }: { row: ScanRow; meta: Meta }) {
  const active = [...row.signals, ...(row.warnings ?? [])]
  if (active.length === 0) {
    return (
      <span
        role="img"
        aria-label="No active sign"
        title="No active sign"
        className="text-muted-foreground"
      >
        {DASH}
      </span>
    )
  }
  return <SignalTags signals={meta.signals} active={active} />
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
