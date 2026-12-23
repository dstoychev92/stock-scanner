import { useContext } from "react"

import type { SignalInfo } from "@/api/types"
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip"
import { cn } from "@/lib/utils"

import { SelectedRowContext } from "./selectedRow"

// How many tags fit in the column, whose width in `RatedTable` follows the table's.
const FIT_NARROW = 6
const FIT_WIDE = 10

const TAG =
  "block w-5.5 rounded-xs bg-muted text-center text-[11px] leading-4 text-muted-foreground tabular-nums"

interface SignalTagsProps {
  /** All signals, ordered by group. */
  signals: SignalInfo[]
  /** The ids of the active ones. */
  active: string[]
}

/** The active signals on one line, as small tags with their meaning in a tooltip. */
export function SignalTags({ signals, active }: SignalTagsProps) {
  const shown = signals.filter(({ id }) => active.includes(id))
  const narrow = tagsBeforeRest(shown.length, FIT_NARROW)
  const wide = tagsBeforeRest(shown.length, FIT_WIDE)
  return (
    <ul className="flex gap-0.5">
      {shown.slice(0, wide).map(({ id, name, description }, index) => (
        <li key={id} className={cn(index >= narrow && "hidden @5xl:list-item")}>
          <Tooltip>
            <TooltipTrigger asChild>
              <span className={TAG}>{id}</span>
            </TooltipTrigger>
            <TooltipContent>
              <span>
                <strong>{name}.</strong> {description}
              </span>
            </TooltipContent>
          </Tooltip>
        </li>
      ))}
      {narrow < shown.length && (
        <li className="@5xl:hidden">
          <Rest count={shown.length - narrow} signals={shown} />
        </li>
      )}
      {wide < shown.length && (
        <li className="hidden @5xl:list-item">
          <Rest count={shown.length - wide} signals={shown} />
        </li>
      )}
    </ul>
  )
}

/** All of them if they fit, else one less than fits: the last place is for the "+n". */
function tagsBeforeRest(count: number, fit: number): number {
  return count <= fit ? count : fit - 1
}

interface RestProps {
  /** How many signals have no tag of their own. */
  count: number
  /** All active signals. */
  signals: SignalInfo[]
}

/** The tag "+n" with the list of all active signals. */
function Rest({ count, signals }: RestProps) {
  const isInSelectedRow = useContext(SelectedRowContext)
  return (
    <Tooltip>
      <TooltipTrigger
        aria-label={`+${count} more signals`}
        // Tab stops at the selected row only, not at every row in view.
        tabIndex={isInSelectedRow ? 0 : -1}
        className={cn(TAG, "cursor-pointer font-medium text-foreground")}
      >
        +{count}
      </TooltipTrigger>
      <TooltipContent>
        <ul>
          {signals.map(({ id, name }) => (
            <li key={id}>
              <strong className="inline-block w-6">{id}</strong> {name}
            </li>
          ))}
        </ul>
      </TooltipContent>
    </Tooltip>
  )
}
