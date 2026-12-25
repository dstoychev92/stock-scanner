import {
  type ColumnDef,
  FlexRender,
  type Row,
  type SortingState,
  useTable,
} from "@tanstack/react-table"
import { measureElement, useVirtualizer } from "@tanstack/react-virtual"
import { ArrowDown, ArrowUp } from "lucide-react"
import {
  type KeyboardEvent,
  memo,
  type ReactNode,
  type RefObject,
  useCallback,
  useEffect,
  useId,
  useRef,
} from "react"

import type { ExcludedStock, ScanRow } from "@/api/types"
import { cn } from "@/lib/utils"

import {
  CurrentRowContext,
  HasCurrentRowContext,
  RowStateContext,
} from "./currentRow"
import { features } from "./tableFeatures"

const ROW_HEIGHT = 36
const HEADER_HEIGHT = 40
const OVERSCAN_ROWS = 8
/** Of an expanded row that was never in view; each is measured once it is. */
const EXPANDED_HEIGHT = 220

/** What rows show below themselves when they are expanded. */
export interface Expansion<T> {
  /** The tickers of the expanded rows. */
  expanded: ReadonlySet<string>
  onToggle: (ticker: string) => void
  render: (row: T) => ReactNode
}

interface StockTableProps<T extends ScanRow | ExcludedStock> {
  label: string
  /** Must stay the same between renders, like `rows`. */
  columns: ColumnDef<typeof features, T>[]
  rows: T[]
  sorting: SortingState
  /** The id of the column whose header shows the direction. */
  onSort?: (columnId: string) => void
  /** Opens the details of a stock. */
  onOpen: (ticker: string) => void
  /** The stock whose details are open. */
  selected: string | null
  /** The row that the keys act on; the first one if this is null or not in the table. */
  current: string | null
  onCurrent: (ticker: string) => void
  /** Without it a click on a row opens the details. */
  expansion?: Expansion<T>
  /** The table goes back to its top when this changes. */
  scrollKey: string
  tableRef: RefObject<HTMLTableElement | null>
  /** Shown instead of rows when there are none. */
  empty: ReactNode
}

/** A table of stocks that renders only the rows in view. */
export function StockTable<T extends ScanRow | ExcludedStock>({
  label,
  columns,
  rows,
  sorting,
  onSort,
  onOpen,
  selected,
  current,
  onCurrent,
  expansion,
  scrollKey,
  tableRef,
  empty,
}: StockTableProps<T>) {
  const id = useId()
  const scrollRef = useRef<HTMLDivElement>(null)
  const table = useTable({
    features,
    columns,
    data: rows,
    getRowId: (row) => row.ticker,
    state: { sorting },
  })
  const sorted = table.getRowModel().rows
  const indexOf = (ticker: string | null) =>
    ticker === null ? -1 : sorted.findIndex((row) => row.id === ticker)
  const currentIndex = indexOf(current)
  const estimateSize = (index: number) =>
    expansion?.expanded.has(sorted[index]?.id ?? "")
      ? EXPANDED_HEIGHT
      : ROW_HEIGHT

  // The app is built without the React compiler, which is what the rule is about.
  // eslint-disable-next-line react-hooks/incompatible-library
  const virtualizer = useVirtualizer({
    count: sorted.length,
    getScrollElement: () => scrollRef.current,
    estimateSize,
    // Heights are kept by ticker, so that they survive another order.
    getItemKey: useCallback(
      (index: number) => sorted[index]?.id ?? index,
      [sorted]
    ),
    // Only expanded rows differ in height.
    measureElement: (element, entry, instance) =>
      element.hasAttribute("data-expanded")
        ? measureElement(element, entry, instance)
        : ROW_HEIGHT,
    overscan: OVERSCAN_ROWS,
    // The sticky header takes the first pixels of the scrolled area.
    scrollMargin: HEADER_HEIGHT,
    scrollPaddingStart: HEADER_HEIGHT,
    // A selected stock from the URL starts in view, with some rows above it.
    initialOffset: () =>
      sorted
        .slice(0, Math.max(0, indexOf(selected) - 4))
        .reduce((height, _, index) => height + estimateSize(index), 0),
  })

  const shownKey = useRef(scrollKey)
  useEffect(() => {
    if (shownKey.current === scrollKey) return
    shownKey.current = scrollKey
    if (scrollRef.current) scrollRef.current.scrollTop = 0
  }, [scrollKey])

  const activate = expansion?.onToggle ?? onOpen
  const moveTo = (index: number) => {
    const row = sorted.at(index)
    if (!row) return
    onCurrent(row.id)
    // Open details follow the keys.
    if (selected !== null) onOpen(row.id)
    virtualizer.scrollToIndex(index)
  }

  const onKeyDown = (event: KeyboardEvent) => {
    // Not for keys pressed on the buttons in the header and in the rows.
    if (event.target !== event.currentTarget) return
    const step = { ArrowDown: 1, ArrowUp: -1, Enter: 0, " ": 0 }[event.key]
    if (step === undefined || sorted.length === 0) return
    event.preventDefault()
    if (step === 0) {
      const row = sorted.at(Math.max(currentIndex, 0))
      if (!row) return
      onCurrent(row.id)
      activate(row.id)
      virtualizer.scrollToIndex(Math.max(currentIndex, 0))
    } else if (currentIndex === -1) {
      moveTo(0)
    } else {
      moveTo(Math.min(Math.max(currentIndex + step, 0), sorted.length - 1))
    }
  }

  const items = virtualizer.getVirtualItems()
  const before = (items.at(0)?.start ?? HEADER_HEIGHT) - HEADER_HEIGHT
  const after =
    virtualizer.getTotalSize() -
    ((items.at(-1)?.end ?? HEADER_HEIGHT) - HEADER_HEIGHT)
  const rowId = (ticker: string) => `${id}-${ticker}`
  const isCurrentInView = items.some(({ index }) => index === currentIndex)

  return (
    <div
      ref={scrollRef}
      // The browser must not correct the position too when a row above changes its height.
      // Relative, so that the texts for screen readers inside do not make the page itself scroll.
      className="group/table relative min-h-0 flex-1 overflow-y-auto border-y [overflow-anchor:none] has-[table:focus-visible]:outline-2 has-[table:focus-visible]:-outline-offset-2"
    >
      {/* Its width is that of the table without the scroll bar, for the expanded rows. */}
      <div className="@container">
        <table
          ref={tableRef}
          // Rows outside the view do not exist, so the focus stays on the table.
          tabIndex={0}
          role={expansion ? "treegrid" : "grid"}
          aria-label={label}
          aria-rowcount={sorted.length + 1}
          aria-activedescendant={
            isCurrentInView && current ? rowId(current) : undefined
          }
          onKeyDown={onKeyDown}
          className="w-full table-fixed border-separate border-spacing-0 outline-none"
        >
          <thead>
            {table.getHeaderGroups().map((group) => (
              <tr key={group.id} aria-rowindex={1}>
                {group.headers.map((header) => {
                  const { className, sortBy, note } =
                    header.column.columnDef.meta ?? {}
                  const order = sorting[0]?.id === header.id ? sorting[0] : null
                  const isSortable = sortBy !== undefined && onSort
                  const name = <table.FlexRender header={header} />
                  return (
                    <th
                      key={header.id}
                      scope="col"
                      style={{ height: HEADER_HEIGHT }}
                      aria-sort={
                        isSortable
                          ? order === null
                            ? "none"
                            : order.desc
                              ? "descending"
                              : "ascending"
                          : undefined
                      }
                      className={cn(
                        "sticky top-0 z-10 border-b bg-background px-1.5 text-left font-medium",
                        className
                      )}
                    >
                      {isSortable ? (
                        <button
                          type="button"
                          className="max-w-full cursor-pointer rounded-xs text-left leading-4 whitespace-nowrap hover:underline"
                          onClick={() => {
                            onSort(header.id)
                          }}
                        >
                          {/* The arrow is on the first line: a note may fill the column. */}
                          <span className="flex items-center gap-1">
                            {name}
                            {order !== null &&
                              (order.desc ? (
                                <ArrowDown
                                  aria-hidden
                                  className="size-3 shrink-0"
                                />
                              ) : (
                                <ArrowUp
                                  aria-hidden
                                  className="size-3 shrink-0"
                                />
                              ))}
                          </span>
                          {note !== undefined && (
                            <span className="block text-[11px] font-normal text-muted-foreground">
                              {note}
                            </span>
                          )}
                        </button>
                      ) : (
                        name
                      )}
                    </th>
                  )
                })}
              </tr>
            ))}
          </thead>
          <HasCurrentRowContext value={isCurrentInView}>
            <Spacer height={before} />
            {items.map(({ index, key }) => {
              const row = sorted[index]
              if (!row) return null
              return (
                <StockRow
                  key={key}
                  id={rowId(row.id)}
                  row={row}
                  index={index}
                  isSelected={row.id === selected}
                  isCurrent={index === currentIndex}
                  isExpanded={expansion?.expanded.has(row.id)}
                  renderExpanded={expansion?.render}
                  onActivate={activate}
                  onCurrent={onCurrent}
                  measure={virtualizer.measureElement}
                />
              )
            })}
            <Spacer height={after} />
          </HasCurrentRowContext>
        </table>
      </div>
      {sorted.length === 0 && empty}
    </div>
  )
}

interface StockRowProps<T extends ScanRow | ExcludedStock> {
  id: string
  row: Row<typeof features, T>
  /** Its position in the whole table. */
  index: number
  /** Whether the details of its stock are open. */
  isSelected: boolean
  /** Whether the keys act on it. */
  isCurrent: boolean
  /** Undefined in a table whose rows do not expand. */
  isExpanded: boolean | undefined
  renderExpanded: ((row: T) => ReactNode) | undefined
  /** What a click on the row does. */
  onActivate: (ticker: string) => void
  onCurrent: (ticker: string) => void
  measure: (element: HTMLElement | null) => void
}

/** One stock: its row, and below it what it shows when it is expanded. */
function StockRowContent<T extends ScanRow | ExcludedStock>({
  id,
  row,
  index,
  isSelected,
  isCurrent,
  isExpanded,
  renderExpanded,
  onActivate,
  onCurrent,
  measure,
}: StockRowProps<T>) {
  return (
    <tbody
      ref={measure}
      data-index={index}
      data-expanded={isExpanded ? "" : undefined}
    >
      <CurrentRowContext value={isCurrent}>
        <tr
          id={id}
          aria-rowindex={index + 2}
          aria-selected={isSelected}
          aria-expanded={isExpanded}
          aria-level={isExpanded === undefined ? undefined : 1}
          style={{ height: ROW_HEIGHT }}
          onClick={(event) => {
            // A link in the row leads elsewhere.
            if (event.target instanceof Element && event.target.closest("a")) {
              return
            }
            onCurrent(row.id)
            onActivate(row.id)
          }}
          className={cn(
            "cursor-pointer hover:bg-muted/60",
            isSelected && "bg-selected hover:bg-selected",
            // Shown only while the keys act on the table.
            isCurrent &&
              "-outline-offset-2 outline-ring group-has-[table:focus-visible]/table:outline-2"
          )}
        >
          <RowStateContext value={{ isSelected, isExpanded: !!isExpanded }}>
            {row.getAllCells().map((cell) => (
              <td
                key={cell.id}
                className={cn(
                  "overflow-hidden px-1.5 py-0",
                  !isExpanded && "border-b",
                  isSelected &&
                    "first:shadow-[inset_2px_0_0_var(--color-ring)]",
                  cell.column.columnDef.meta?.className
                )}
              >
                <FlexRender cell={cell} />
              </td>
            ))}
          </RowStateContext>
        </tr>
        {isExpanded && renderExpanded && (
          <tr aria-level={2}>
            {/* One cell as wide as the table. Spanning the columns would not do: which of them
                are hidden depends on the width, and a span over more makes new ones. */}
            <td className="p-0">
              <div className="w-[100cqw] border-b">
                {renderExpanded(row.original)}
              </div>
            </td>
          </tr>
        )}
      </CurrentRowContext>
    </tbody>
  )
}

/** Scrolling renders the table many times a second: rows that stay are not rendered again. */
const StockRow = memo(StockRowContent) as typeof StockRowContent

/** Takes the place of the rows that are not rendered. */
function Spacer({ height }: { height: number }) {
  if (height <= 0) return null
  return (
    <tbody aria-hidden>
      <tr style={{ height }} />
    </tbody>
  )
}
