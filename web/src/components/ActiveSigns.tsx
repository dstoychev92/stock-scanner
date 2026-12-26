import type { SignalInfo } from "@/api/types"
import { Hint } from "@/components/Hint"
import { SignBadge } from "@/components/SignBadge"
import { SignText } from "@/components/SignText"

interface ActiveSignsProps {
  signs: SignalInfo[]
  /** Shown without any. */
  none: string
}

/** The active signs of a stock with their badges and names. */
export function ActiveSigns({ signs, none }: ActiveSignsProps) {
  if (signs.length === 0) return <p className="text-muted-foreground">{none}</p>
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1">
      {signs.map((sign) => (
        <li key={sign.id} className="flex items-center gap-1.5">
          <SignBadge kind={sign.kind}>{sign.id}</SignBadge>
          <Hint text={<SignText sign={sign} />}>{sign.name}</Hint>
        </li>
      ))}
    </ul>
  )
}
