import { ArrowDown, ArrowUp } from "lucide-react"

import type { Meta } from "@/api/types"
import { Hint } from "@/components/Hint"
import { DASH } from "@/lib/format"
import { cn } from "@/lib/utils"

import { type Column, type ColumnId, isCount } from "./columns"
import { DifferenceBar } from "./DifferenceBar"
import type { Scale } from "./scale"
import { type SubjectRow, subjectId } from "./statistics"
import { SubjectName } from "./SubjectName"

// The rows below the header stick under it, so their height is fixed.
const HEADER_HEIGHT = 44
const ROW_HEIGHT = 29

/** Widths in a narrow table, in a wider one, and with room for bars beside the numbers. */
const WIDTHS: Record<ColumnId, string> = {
  cases: "w-18 @4xl:w-22 @5xl:w-24",
  stocks: "w-13 @4xl:w-16 @5xl:w-18",
  mean_return: "w-14 @4xl:w-16 @5xl:w-20",
  mean_over_baseline: "w-16 @4xl:w-22 @5xl:w-42",
  mean_excess_return: "w-16 @4xl:w-22 @5xl:w-42",
  median_return: "w-14 @4xl:w-16 @5xl:w-20",
  positive_share: "w-15 @4xl:w-16 @5xl:w-20",
  beat_benchmark_share: "w-13 @4xl:w-14 @5xl:w-20",
  mean_drop: "w-16 @4xl:w-19 @5xl:w-24",
  benchmark_mean_return: "w-14 @4xl:w-17 @5xl:w-24",
}

interface StatisticsTableProps {
  label: string
  /** The heading of the first column. */
  subjectHeading: string
  columns: Column[]
  /** Always first and apart from the others: what they are compared with. */
  references: SubjectRow[]
  /** In the order to show. */
  rows: SubjectRow[]
  /** More rows under a heading of their own, in the order to show. */
  morePart?: { name: string; description: string; rows: SubjectRow[] }
  /** The range of the bars, by column. */
  scales: Partial<Record<ColumnId, Scale>>
  sortBy: ColumnId | null
  descending: boolean
  onSort: (column: ColumnId) => void
  /** Shown instead of figures that are based on too few cases. */
  tooFewCases: string
  meta: Meta
}

/** The figures of some subjects of the backtest, one per row. */
export function StatisticsTable({
  label,
  subjectHeading,
  columns,
  references,
  rows,
  morePart,
  scales,
  sortBy,
  descending,
  onSort,
  tooFewCases,
  meta,
}: StatisticsTableProps) {
  const cells = { columns, scales, tooFewCases, meta }
  return (
    <div className="@container relative min-h-0 max-w-[1600px] overflow-auto border-y">
      <table
        aria-label={label}
        className="w-full min-w-[720px] table-fixed border-separate border-spacing-0"
      >
        <thead>
          <tr>
            <th
              scope="col"
              style={{ height: HEADER_HEIGHT }}
              className="sticky top-0 z-10 border-b bg-background px-2 text-left font-medium"
            >
              {subjectHeading}
            </th>
            {columns.map(({ id, name }) => (
              <th
                key={id}
                scope="col"
                aria-sort={
                  sortBy !== id
                    ? "none"
                    : descending
                      ? "descending"
                      : "ascending"
                }
                className={cn(
                  "sticky top-0 z-10 border-b bg-background px-1 text-right leading-4 font-medium @5xl:px-1.5",
                  WIDTHS[id]
                )}
              >
                <button
                  type="button"
                  className="inline-flex max-w-full cursor-pointer items-center justify-end gap-1 rounded-xs text-right hover:underline"
                  onClick={() => {
                    onSort(id)
                  }}
                >
                  {sortBy === id &&
                    (descending ? (
                      <ArrowDown aria-hidden className="size-3 shrink-0" />
                    ) : (
                      <ArrowUp aria-hidden className="size-3 shrink-0" />
                    ))}
                  {name}
                </button>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {references.map((row, index) => (
            <Row
              key={subjectId(row.subject)}
              row={row}
              {...cells}
              top={HEADER_HEIGHT + index * ROW_HEIGHT}
              isLast={index === references.length - 1}
            />
          ))}
        </tbody>
        <tbody>
          {rows.map((row) => (
            <Row key={subjectId(row.subject)} row={row} {...cells} />
          ))}
        </tbody>
        {morePart && morePart.rows.length > 0 && (
          <tbody>
            <tr style={{ height: ROW_HEIGHT }}>
              <th
                scope="rowgroup"
                colSpan={columns.length + 1}
                className="border-b px-2 pt-3 text-left font-semibold"
              >
                <Hint text={morePart.description}>{morePart.name}</Hint>
              </th>
            </tr>
            {morePart.rows.map((row) => (
              <Row key={subjectId(row.subject)} row={row} {...cells} />
            ))}
          </tbody>
        )}
      </table>
    </div>
  )
}

interface RowProps extends Pick<
  StatisticsTableProps,
  "columns" | "scales" | "tooFewCases" | "meta"
> {
  row: SubjectRow
  /** Where a row that stays in view sticks; the others scroll. */
  top?: number
  /** Whether it is the last of the rows that stay in view. */
  isLast?: boolean
}

function Row({
  row: { subject, statistic },
  columns,
  scales,
  tooFewCases,
  meta,
  top,
  isLast = false,
}: RowProps) {
  const cell = cn(
    "border-b px-1 py-0 @5xl:px-1.5",
    top !== undefined && "sticky z-10 bg-muted",
    isLast && "border-b-2 border-b-muted-foreground"
  )
  const shown = statistic.enough_cases
    ? columns
    : columns.filter(({ id }) => isCount(id))
  return (
    <tr style={{ height: ROW_HEIGHT }}>
      <th
        scope="row"
        style={{ top }}
        className={cn(
          cell,
          "pl-2 text-left font-normal @5xl:pl-2",
          top !== undefined && "truncate font-medium"
        )}
      >
        <SubjectName subject={subject} meta={meta} />
      </th>
      {shown.map(({ id, format, hasBar }) => {
        const value = statistic[id]
        const scale = scales[id]
        return (
          <td
            key={id}
            style={{ top }}
            className={cn(cell, "text-right tabular-nums")}
          >
            {value === null ? (
              DASH
            ) : hasBar && scale ? (
              <span className="flex flex-col @5xl:flex-row @5xl:items-center @5xl:gap-2">
                <span className="leading-4 @5xl:w-14 @5xl:shrink-0">
                  {format(value)}
                </span>
                <DifferenceBar
                  value={value}
                  scale={scale}
                  className="h-2 @5xl:h-3.5 @5xl:flex-1"
                />
              </span>
            ) : (
              format(value)
            )}
          </td>
        )
      })}
      {!statistic.enough_cases && (
        <td
          colSpan={columns.length - shown.length}
          style={{ top }}
          className={cn(cell, "pl-4 text-muted-foreground @5xl:pl-4")}
        >
          {tooFewCases}
        </td>
      )}
    </tr>
  )
}
