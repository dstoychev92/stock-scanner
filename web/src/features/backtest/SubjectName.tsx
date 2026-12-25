import type { Meta, Subject } from "@/api/types"
import { Hint } from "@/components/Hint"
import { SignBadge } from "@/components/SignBadge"
import { SignText } from "@/components/SignText"

/** What a row is about; a sign with its badge and its description on hover and focus. */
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
    <span className="flex items-center gap-1.5">
      <SignBadge kind={signal.kind}>{signal.id}</SignBadge>
      <Hint
        text={<SignText sign={signal} />}
        className="no-underline hover:underline"
      >
        {subject.name}
      </Hint>
    </span>
  )
}
