import type { ReactNode } from "react"

import type { TrackRecord } from "@/api/types"
import { Hint } from "@/components/Hint"
import { cn } from "@/lib/utils"

export interface Column<T> {
  name: string
  /** What it means, on hover and focus. */
  hint?: string
  cell: (value: T) => ReactNode
  /** The width, and what else differs from a column of numbers. */
  className: string
}

export interface Side<T> {
  /** Null for a table with one side whose section says what it is about. */
  name: string | null
  hint?: string
  /** One value per row, in the order of the rows. */
  values: T[]
}

interface SideBySideTableProps<T> {
  label: string
  rowHeading: string
  rows: string[]
  sides: Side<T>[]
  columns: Column<T>[]
  /** For figures: which are too few to judge by, and how these are marked. */
  fewCases?: {
    isFew: (value: T) => boolean
    mark: TrackRecord["texts"]["too_few_cases"]
  }
}

/** The same columns once for each side, so that a row compares the sides. */
export function SideBySideTable<T>({
  label,
  rowHeading,
  rows,
  sides,
  columns,
  fewCases,
}: SideBySideTableProps<T>) {
  const hasSideNames = sides.some(({ name }) => name !== null)
  const width = columns.length + (fewCases ? 1 : 0)
  // A line between the sides.
  const isFirst = (side: number, column: number) =>
    side > 0 && column === 0 && "border-l pl-4"
  return (
    <div className="max-w-full overflow-x-auto border-y">
      <table aria-label={label} className="border-separate border-spacing-0">
        <thead>
          {hasSideNames && (
            <tr>
              <td />
              {sides.map(({ name, hint }, side) => (
                <th
                  key={side}
                  scope="colgroup"
                  colSpan={width}
                  className={cn(
                    "px-2 pt-1 text-left font-medium",
                    side > 0 && "border-l pl-4"
                  )}
                >
                  {hint ? <Hint text={hint}>{name}</Hint> : name}
                </th>
              ))}
            </tr>
          )}
          <tr>
            <th
              scope="col"
              className="w-36 border-b px-2 py-1 text-left font-medium"
            >
              {rowHeading}
            </th>
            {sides.map((_, side) => [
              ...columns.map(({ name, hint, className }, index) => (
                <th
                  key={`${side} ${name}`}
                  scope="col"
                  className={cn(
                    "border-b px-2 py-1 text-right font-medium",
                    className,
                    isFirst(side, index)
                  )}
                >
                  {hint ? <Hint text={hint}>{name}</Hint> : name}
                </th>
              )),
              fewCases && (
                <td key={`${side} mark`} className="w-30 border-b px-2" />
              ),
            ])}
          </tr>
        </thead>
        {/* The frame has the last line. */}
        <tbody className="[&>tr:last-child>*]:border-b-0">
          {rows.map((row, place) => (
            <tr key={row}>
              <th
                scope="row"
                className="border-b px-2 py-1 text-left font-normal"
              >
                {row}
              </th>
              {sides.map(({ values }, side) => {
                const value = values[place]
                if (value === undefined) return null
                const isFew = fewCases?.isFew(value) ?? false
                return [
                  ...columns.map(({ name, cell, className }, index) => (
                    <td
                      key={`${side} ${name}`}
                      className={cn(
                        "border-b px-2 py-1 text-right tabular-nums",
                        isFew && "text-muted-foreground",
                        className,
                        isFirst(side, index)
                      )}
                    >
                      {cell(value)}
                    </td>
                  )),
                  fewCases && (
                    <td
                      key={`${side} mark`}
                      className="border-b px-2 text-xs whitespace-nowrap text-muted-foreground italic"
                    >
                      {isFew && (
                        <Hint text={fewCases.mark.description}>
                          {fewCases.mark.name}
                        </Hint>
                      )}
                    </td>
                  ),
                ]
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
