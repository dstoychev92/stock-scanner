import { X } from "lucide-react"
import type { Ref } from "react"

import { Button } from "@/components/ui/button"

interface DecisionNoticeProps {
  ref: Ref<HTMLDivElement>
  /** What the last decision changed; null if there was none or it was refused. */
  message: string | null
  /** Why it was refused. */
  error: Error | null
  onDismiss: () => void
}

/** Says at the lower edge of the page, wherever it is scrolled to, what a decision did. */
export function DecisionNotice({
  ref,
  message,
  error,
  onDismiss,
}: DecisionNoticeProps) {
  const text = error?.message ?? message
  return (
    // Always there, so that screen readers notice what appears in it.
    <div
      ref={ref}
      tabIndex={-1}
      role={error ? "alert" : "status"}
      aria-label="Your decision"
      className="sticky -bottom-3 -mx-4 -mb-3 outline-none"
    >
      {text !== null && (
        <div className="flex items-center gap-3 border-t bg-muted px-4 py-1">
          <p className="font-medium">{text}</p>
          <Button
            size="icon-xs"
            variant="ghost"
            aria-label="Dismiss"
            className="ml-auto"
            onClick={onDismiss}
          >
            <X aria-hidden />
          </Button>
        </div>
      )}
    </div>
  )
}
