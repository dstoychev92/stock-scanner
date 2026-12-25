import { useContext } from "react"

import type { SignalInfo } from "@/api/types"
import { SignBadge, WarningMark } from "@/components/SignBadge"
import { SignText } from "@/components/SignText"
import { signTag } from "@/components/signTag"
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip"
import { cn } from "@/lib/utils"

import { CurrentRowContext } from "./currentRow"

// In pixels: the room in the column, whose width is in `RatedTable`, and what a badge takes,
// whose widths are in `signTag`.
const ROOM = 196
const WIDTHS: Record<SignalInfo["kind"], number> = { good: 20, warning: 28 }
const GAP = 2

interface SignalTagsProps {
  /** All signs, the good ones by group, then the warnings. */
  signals: SignalInfo[]
  /** The ids of the active ones. */
  active: string[]
}

/** The active signs on one line, as small badges with their meaning in a tooltip. */
export function SignalTags({ signals, active }: SignalTagsProps) {
  const shown = signals.filter(({ id }) => active.includes(id))
  const tags = shown.slice(0, countThatFits(shown))
  const rest = shown.slice(tags.length)
  return (
    <ul className="flex gap-0.5">
      {tags.map((sign) => (
        <li key={sign.id} className="flex">
          <Tooltip>
            <TooltipTrigger asChild>
              <span className="flex">
                {sign.kind === "warning" && (
                  <span className="sr-only">Warning sign </span>
                )}
                <SignBadge kind={sign.kind}>{sign.id}</SignBadge>
              </span>
            </TooltipTrigger>
            <TooltipContent>
              <SignText sign={sign} />
            </TooltipContent>
          </Tooltip>
        </li>
      ))}
      {rest.length > 0 && (
        <li className="flex">
          <Rest rest={rest} signs={shown} />
        </li>
      )}
    </ul>
  )
}

/** All of them, or as many as leave room for the "+n". */
function countThatFits(signs: SignalInfo[]): number {
  if (widthOf(signs) <= ROOM) return signs.length
  let count = signs.length - 1
  while (
    count > 0 &&
    widthOf(signs.slice(0, count)) + GAP + WIDTHS[kindOf(signs.slice(count))] >
      ROOM
  ) {
    count -= 1
  }
  return count
}

function widthOf(signs: SignalInfo[]): number {
  return signs.reduce((sum, { kind }) => sum + WIDTHS[kind] + GAP, -GAP)
}

/** The "+n" is a warning as soon as one is behind it. */
function kindOf(rest: SignalInfo[]): SignalInfo["kind"] {
  return rest.some(({ kind }) => kind === "warning") ? "warning" : "good"
}

interface RestProps {
  /** The signs that have no badge of their own. */
  rest: SignalInfo[]
  /** All active signs. */
  signs: SignalInfo[]
}

/** The badge "+n" with the list of all active signs. */
function Rest({ rest, signs }: RestProps) {
  const isInCurrentRow = useContext(CurrentRowContext)
  const kind = kindOf(rest)
  return (
    <Tooltip>
      <TooltipTrigger
        aria-label={`+${rest.length} more signs${kind === "warning" ? ", with warning signs" : ""}`}
        // Tab stops at the current row only, not at every row in view.
        tabIndex={isInCurrentRow ? 0 : -1}
        className={cn(signTag(kind), "cursor-pointer font-medium")}
      >
        {kind === "warning" && <WarningMark />}+{rest.length}
      </TooltipTrigger>
      <TooltipContent>
        <ul className="flex flex-col gap-0.5">
          {signs.map(({ id, kind, name }) => (
            <li key={id} className="flex items-center gap-1.5">
              <span className="flex w-7">
                <SignBadge kind={kind}>{id}</SignBadge>
              </span>{" "}
              {name}
            </li>
          ))}
        </ul>
      </TooltipContent>
    </Tooltip>
  )
}
