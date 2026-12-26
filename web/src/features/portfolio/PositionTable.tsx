import { useNavigate } from "react-router"

import type { Meta, Position } from "@/api/types"
import { positionPath } from "@/app/sections"
import { cn } from "@/lib/utils"

import { CELL, HEADING, NUMBER } from "./cells"
import type { PositionColumn } from "./positionColumns"
import { SellButton } from "./record/SellButton"

interface PositionTableProps {
  label: string
  columns: PositionColumn[]
  positions: Position[]
  benchmark: string
  meta: Meta
  /** Whether the rows end with a button for a sale. */
  canSell?: boolean
}

/** Positions with their figures. A click on a row opens the position, as the link in it does. */
export function PositionTable({
  label,
  columns,
  positions,
  benchmark,
  meta,
  canSell = false,
}: PositionTableProps) {
  const navigate = useNavigate()
  return (
    // Relative, so that the texts for screen readers inside do not make the page itself scroll.
    <div className="relative max-w-full overflow-x-auto border-t">
      <table aria-label={label} className="border-separate border-spacing-0">
        <thead>
          <tr>
            {columns.map(({ id, name, note, isNumber }) => (
              <th
                key={id}
                scope="col"
                className={cn(HEADING, isNumber ? "text-right" : "text-left")}
              >
                {name(benchmark)}
                {note !== undefined && (
                  <span className="block text-[11px] leading-4 font-normal text-muted-foreground">
                    {note}
                  </span>
                )}
              </th>
            ))}
            {canSell && (
              <th scope="col" className={HEADING}>
                <span className="sr-only">Sale</span>
              </th>
            )}
          </tr>
        </thead>
        <tbody>
          {positions.map((position) => (
            <tr
              key={position.id}
              className="cursor-pointer hover:bg-muted/60"
              onClick={(event) => {
                // Links, buttons and explanations in the row do something else.
                if (
                  event.target instanceof Element &&
                  !event.target.closest("a, button")
                ) {
                  void navigate(positionPath(position.id))
                }
              }}
            >
              {columns.map(({ id, isNumber, Cell }) => (
                <td
                  key={id}
                  className={cn(
                    CELL,
                    isNumber && NUMBER,
                    id === "stock" && "max-w-44 min-w-28",
                    id === "plan" && "min-w-40"
                  )}
                >
                  <Cell position={position} meta={meta} />
                </td>
              ))}
              {canSell && (
                <td className={cn(CELL, "text-right")}>
                  <SellButton position={position} isSmall />
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
