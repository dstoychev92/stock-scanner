import type { AlertsNotCheckedForAll } from "@/api/types"

interface NotCheckedLinesProps {
  entries: AlertsNotCheckedForAll[]
  /** What stands before the names of the rules. */
  label?: string
}

/** Which rules could not be checked, and why; nothing if all were. */
export function NotCheckedLines({
  entries,
  label = "Not checked",
}: NotCheckedLinesProps) {
  if (entries.length === 0) return null
  return (
    <ul aria-label={label} className="text-xs text-muted-foreground">
      {entries.map(({ triggers, reason }) => (
        <li key={`${triggers.join()} ${reason}`}>
          {label}: {triggers.join(", ")}. {reason}
        </li>
      ))}
    </ul>
  )
}
