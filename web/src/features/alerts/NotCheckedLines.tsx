import type { AlertsNotChecked } from "@/api/types"

/** Which rules could not be checked for a stock, and why; nothing if all were. */
export function NotCheckedLines({ entries }: { entries: AlertsNotChecked[] }) {
  if (entries.length === 0) return null
  return (
    <ul aria-label="Not checked" className="text-xs text-muted-foreground">
      {entries.map(({ triggers, reason }) => (
        <li key={reason}>
          Not checked: {triggers.join(", ")}. {reason}
        </li>
      ))}
    </ul>
  )
}
