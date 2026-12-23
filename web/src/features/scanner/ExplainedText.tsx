import type { ReactNode } from "react"

import type { Explanation, Meta } from "@/api/types"

interface ExplainedTextProps {
  explanation: Explanation
  meta: Meta
  children: ReactNode
}

/** A part of the explanation beside the data it is about, marked as such. */
export function ExplainedText({
  explanation,
  meta,
  children,
}: ExplainedTextProps) {
  return (
    <div className="border-l-2 border-muted-foreground/50 pl-2">
      <p className="text-xs text-muted-foreground">
        {meta.explanation.name}
        {explanation.sample_notice !== null && `. ${explanation.sample_notice}`}
      </p>
      {children}
    </div>
  )
}
