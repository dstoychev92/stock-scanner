import { Check, TriangleAlert } from "lucide-react"

import type { Meta } from "@/api/types"

interface ChanceMarkProps {
  confirmed: boolean
  meta: Meta
}

/** Whether the check on later years confirms a time span. It stands beside every chance. */
export function ChanceMark({ confirmed, meta }: ChanceMarkProps) {
  const Icon = confirmed ? Check : TriangleAlert
  return (
    <span className="inline-flex items-center gap-1 whitespace-nowrap">
      <Icon aria-hidden className="size-3.5 shrink-0" />
      {confirmed ? meta.chance.confirmed : meta.chance.not_confirmed}
    </span>
  )
}
