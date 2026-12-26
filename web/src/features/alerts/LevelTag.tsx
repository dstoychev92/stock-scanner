import { Flag, Info, Triangle } from "lucide-react"

import { useMeta } from "@/api/queries"
import type { AlertLevel } from "@/api/types"
import { WarningMark } from "@/components/SignBadge"
import { WARNING_COLORS } from "@/components/signTag"
import { cn } from "@/lib/utils"

// Only what is serious has a colour. An event of a plan looks like a fact, not like trouble.
const LOOKS = {
  serious: { icon: <WarningMark />, colors: WARNING_COLORS },
  warning: {
    icon: <Triangle aria-hidden className="size-2.5 shrink-0" />,
    colors: "bg-muted text-foreground",
  },
  notice: {
    icon: <Info aria-hidden className="size-3 shrink-0" />,
    colors: "bg-muted text-muted-foreground",
  },
  plan: {
    icon: <Flag aria-hidden className="size-3 shrink-0" />,
    colors: "bg-muted text-muted-foreground",
  },
} satisfies Record<AlertLevel, unknown>

interface LevelTagProps {
  level: AlertLevel
  /** Without a colour, for alerts that the user has seen. */
  isQuiet?: boolean
}

/** The level of an alert as a word with an icon, never by its colour alone. */
export function LevelTag({ level, isQuiet = false }: LevelTagProps) {
  const { data: meta } = useMeta()
  const info = meta?.alert_levels.find(({ id }) => id === level)
  const { icon, colors } = LOOKS[level]
  return (
    <span
      title={info?.description}
      className={cn(
        "inline-flex shrink-0 items-center gap-1 rounded-xs border border-transparent px-1.5 text-xs leading-4.5 whitespace-nowrap",
        isQuiet ? "border-border text-muted-foreground" : colors
      )}
    >
      {icon}
      {info?.name}
    </span>
  )
}
