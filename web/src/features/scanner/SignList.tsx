import type { SignalInfo } from "@/api/types"
import { Hint } from "@/components/Hint"
import { SignBadge } from "@/components/SignBadge"
import { SignText } from "@/components/SignText"
import { cn } from "@/lib/utils"

interface SignListProps {
  signs: SignalInfo[]
  /** The ids of the active ones. */
  active: string[]
}

/** Signs with their names; the badges of the active ones are coloured. */
export function SignList({ signs, active }: SignListProps) {
  return (
    <ul className="flex flex-wrap gap-x-3 gap-y-0.5">
      {signs.map((sign) => {
        const { id, kind, name } = sign
        const isActive = active.includes(id)
        return (
          <li
            key={id}
            className={cn("text-xs", !isActive && "text-muted-foreground")}
          >
            <Hint
              text={<SignText sign={sign} />}
              className={cn(
                "inline-flex items-center gap-1 no-underline",
                isActive && "font-medium"
              )}
            >
              <SignBadge kind={kind} isActive={isActive}>
                {id}
              </SignBadge>{" "}
              {name}
            </Hint>
            <span className="sr-only">
              {isActive ? "active" : "not active"}
            </span>
          </li>
        )
      })}
    </ul>
  )
}
