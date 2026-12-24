import {
  type ColumnDef,
  FlexRender,
  type Row,
  type SortingState,
  useTable,
} from "@tanstack/react-table"
import { useVirtualizer } from "@tanstack/react-virtual"
import { ArrowDown, ArrowUp } from "lucide-react"
import {
  type KeyboardEvent,
  memo,
  type ReactNode,
  type RefObject,
  useEffect,
  useId,
  useRef,
} from "react"

import type { ExcludedStock, ScanRow } from "@/api/types"
import { cn } from "@/lib/utils"

import { HasSelectionContext, SelectedRowContext } from "./selectedRow"
import { features } from "./tableFeatures"

const ROW_HEIGHT = 36
const HEADER_HEIGHT = 40
const OVERSCAN_ROWS = 8

interface StockTableProps<T extends ScanRow | ExcludedStock> {
  label: string
  /** Must stay the same between renders, like `rows`. */
  columns: ColumnDef<typeof features, T>[]
  rows: T[]
  sorting: SortingState
  /** The id of the column whose header shows the direction. */
  onSort?: (columnId: string) => void
  onSelect: (ticker: string) => void
  selected: string | null
  /** Where Enter and the arrow keys start when nothing is selected. */
  lastSelected: string | null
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
  onSelect,
  selected,
  lastSelected,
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
  const selectedIndex = indexOf(selected)

  // The app is built without the React compiler, which is what the rule is about.
  // eslint-disable-next-line react-hooks/incompatible-library
  const virtualizer = useVirtualizer({
    count: sorted.length,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => ROW_HEIGHT,
    getItemKey: (index) => sorted[index]?.id ?? index,
    overscan: OVERSCAN_ROWS,
    // The sticky header takes the first pixels of the scrolled area.
    scrollMargin: HEADER_HEIGHT,
    scrollPaddingStart: HEADER_HEIGHT,
    // A selected stock from the URL starts in view, with some rows above it.
    initialOffset: Math.max(0, (selectedIndex - 4) * ROW_HEIGHT),
  })

  const shownKey = useRef(scrollKey)
  useEffect(() => {
    if (shownKey.current === scrollKey) return
    shownKey.current = scrollKey
    if (scrollRef.current) scrollRef.current.scrollTop = 0
  }, [scrollKey])

  const select = (index: number) => {
    const row = sorted.at(index)
    if (!row) return
    onSelect(row.id)
    virtualizer.scrollToIndex(index)
  }

  const onKeyDown = (event: KeyboardEvent) => {
    // Not for keys pressed on the buttons in the header and in the rows.
    if (event.target !== event.currentTarget) return
    const step = { ArrowDown: 1, ArrowUp: -1, Enter: 0 }[event.key]
    if (step === undefined || sorted.length === 0) return
    event.preventDefault()
    if (selectedIndex === -1) {
      select(Math.max(indexOf(lastSelected), 0))
    } else {
      select(Math.min(Math.max(selectedIndex + step, 0), sorted.length - 1))
    }
  }

  const items = virtualizer.getVirtualItems()
  const before = (items.at(0)?.start ?? HEADER_HEIGHT) - HEADER_HEIGHT
  const after =
    virtualizer.getTotalSize() -
    ((items.at(-1)?.end ?? HEADER_HEIGHT) - HEADER_HEIGHT)
  const rowId = (ticker: string) => `${id}-${ticker}`

  return (
    <div
      ref={scrollRef}
      className="@container min-h-0 flex-1 overflow-y-auto border-y has-[table:focus-visible]:outline-2 has-[table:focus-visible]:-outline-offset-2"
    >
      <table
        ref={tableRef}
        // Rows outside the view do not exist, so the focus stays on the table.
        tabIndex={0}
        role="grid"
        aria-label={label}
        aria-rowcount={sorted.length + 1}
        aria-activedescendant={
          items.some(({ index }) => index === selectedIndex) && selected
            ? rowId(selected)
            : undefined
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
        <tbody>
          <HasSelectionContext value={selectedIndex !== -1}>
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
                  onSelect={onSelect}
                />
              )
            })}
            <Spacer height={after} />
          </HasSelectionContext>
        </tbody>
      </table>
      {sorted.length === 0 && empty}
    </div>
  )
}

interface StockRowProps<T extends ScanRow | ExcludedStock> {
  id: string
  row: Row<typeof features, T>
  /** Its position in the whole table. */
  index: number
  isSelected: boolean
  onSelect: (ticker: string) => void
}

function StockRowContent<T extends ScanRow | ExcludedStock>({
  id,
  row,
  index,
  isSelected,
  onSelect,
}: StockRowProps<T>) {
  return (
    <tr
      id={id}
      aria-rowindex={index + 2}
      aria-selected={isSelected}
      style={{ height: ROW_HEIGHT }}
      onClick={() => {
        onSelect(row.id)
      }}
      className={cn(
        "cursor-pointer hover:bg-muted/60",
        isSelected && "bg-selected hover:bg-selected"
      )}
    >
      {row.getAllCells().map((cell) => (
        <td
          key={cell.id}
          className={cn(
            "overflow-hidden border-b px-1.5 py-0",
            isSelected && "first:shadow-[inset_2px_0_0_var(--color-ring)]",
            cell.column.columnDef.meta?.className
          )}
        >
          <SelectedRowContext value={isSelected}>
            <FlexRender cell={cell} />
          </SelectedRowContext>
        </td>
      ))}
    </tr>
  )
}

/** Scrolling renders the table many times a second: rows that stay are not rendered again. */
const StockRow = memo(StockRowContent) as typeof StockRowContent

/** Takes the place of the rows that are not rendered. */
function Spacer({ height }: { height: number }) {
  return height > 0 ? <tr aria-hidden style={{ height }} /> : null
}
