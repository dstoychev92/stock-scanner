import type { Meta, Subject } from "@/api/types"
import { Hint } from "@/components/Hint"
import { SIGNAL_TAG } from "@/components/signalTag"
import { cn } from "@/lib/utils"

/** What a row is about; a signal with its tag and its description on hover and focus. */
export function SubjectName({
  subject,
  meta,
}: {
  subject: Subject
  meta: Meta
}) {
  const signal = meta.signals.find(({ id }) => id === subject.signal)
  if (!signal) return subject.name
  return (
    <span className="flex items-baseline gap-1.5">
      <span className={cn(SIGNAL_TAG, "shrink-0")}>{signal.id}</span>
      <Hint text={signal.description} className="no-underline hover:underline">
        {subject.name}
      </Hint>
    </span>
  )
}
