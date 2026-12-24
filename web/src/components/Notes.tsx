import { cn } from "@/lib/utils"

/** What every display of some statistics must say. */
export function Notes({
  notes,
  className,
}: {
  notes: string[]
  className?: string
}) {
  return (
    <ul
      aria-label="About these statistics"
      className={cn("text-xs text-muted-foreground", className)}
    >
      {notes.map((note) => (
        <li key={note}>{note}</li>
      ))}
    </ul>
  )
}
