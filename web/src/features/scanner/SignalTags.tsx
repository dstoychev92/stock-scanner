import type { SignalInfo } from "@/api/types"
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip"

interface SignalTagsProps {
  /** All signals, ordered by group. */
  signals: SignalInfo[]
  /** The ids of the active ones. */
  active: string[]
}

/** The active signals as small tags with their meaning in a tooltip. */
export function SignalTags({ signals, active }: SignalTagsProps) {
  return (
    <ul className="flex flex-wrap gap-0.5">
      {signals
        .filter(({ id }) => active.includes(id))
        .map(({ id, name, description }) => (
          <li key={id} className="flex">
            <Tooltip>
              <TooltipTrigger asChild>
                <span className="rounded-xs bg-muted px-1 text-[11px] leading-4 text-muted-foreground tabular-nums">
                  {id}
                </span>
              </TooltipTrigger>
              <TooltipContent>
                <span>
                  <strong>{name}.</strong> {description}
                </span>
              </TooltipContent>
            </Tooltip>
          </li>
        ))}
    </ul>
  )
}
