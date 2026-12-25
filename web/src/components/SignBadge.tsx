import { Triangle } from "lucide-react"
import type { ReactNode } from "react"

import type { SignalInfo } from "@/api/types"
import { cn } from "@/lib/utils"

import { signTag } from "./signTag"

interface SignBadgeProps {
  kind: SignalInfo["kind"]
  /** Whether the sign is there today; one that is not has no colour. */
  isActive?: boolean
  className?: string
  /** The id of the sign, or how many there are. */
  children: ReactNode
}

/** The badge of a sign: green for a good one, red and with a triangle for a warning. */
export function SignBadge({
  kind,
  isActive = true,
  className,
  children,
}: SignBadgeProps) {
  return (
    <span className={cn(signTag(kind, isActive), className)}>
      {kind === "warning" && isActive && <WarningMark />}
      {children}
    </span>
  )
}

/** The form that tells a warning from a good sign without its colour. */
export function WarningMark() {
  return (
    <Triangle
      aria-hidden
      data-testid="warning-mark"
      className="size-2 shrink-0 fill-current"
    />
  )
}
