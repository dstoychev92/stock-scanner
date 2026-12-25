import type { ReactNode } from "react"

import type { MissingFigures } from "@/api/types"
import { formatSessionDate } from "@/lib/format"

/** Figures, or why there are none and when the first can come. */
export function FiguresOrReason({
  missing,
  children,
}: {
  missing: MissingFigures | null | undefined
  children: ReactNode
}) {
  if (!missing) return children
  return (
    <p className="border-l-4 py-0.5 pl-3">
      {missing.text}
      {missing.due !== null && (
        <>
          {" "}
          {missing.due_text}{" "}
          <time dateTime={missing.due} className="font-medium tabular-nums">
            {formatSessionDate(missing.due)}
          </time>
          .
        </>
      )}
    </p>
  )
}
