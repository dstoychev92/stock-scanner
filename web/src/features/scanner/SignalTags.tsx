import { useContext } from "react"

import type { SignalInfo } from "@/api/types"
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip"
import { cn } from "@/lib/utils"

import { SelectedRowContext } from "./selectedRow"

// How many tags fit in the column, whose width is in `RatedTable`.
const FIT = 9

const TAG =
  "block w-5 rounded-xs bg-muted text-center text-[11px] leading-4 text-muted-foreground tabular-nums"

interface SignalTagsProps {
  /** All signals, ordered by group. */
  signals: SignalInfo[]
  /** The ids of the active ones. */
  active: string[]
}

/** The active signals on one line, as small tags with their meaning in a tooltip. */
export function SignalTags({ signals, active }: SignalTagsProps) {
  const shown = signals.filter(({ id }) => active.includes(id))
  // All of them if they fit, else one less than fits: the last place is for the "+n".
  const tags = shown.length <= FIT ? shown : shown.slice(0, FIT - 1)
  return (
    <ul className="flex gap-0.5">
      {tags.map(({ id, name, description }) => (
        <li key={id}>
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
      {tags.length < shown.length && (
        <li>
          <Rest count={shown.length - tags.length} signals={shown} />
        </li>
      )}
    </ul>
  )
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
