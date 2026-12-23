/** A bar for a score from 0 to 100, beside its number. */
export function ScoreBar({ score }: { score: number | null }) {
  return (
    <span aria-hidden className="block h-1.5 flex-1 rounded-xs bg-muted">
      <span
        className="block h-full rounded-xs bg-muted-foreground"
        style={{ width: `${score ?? 0}%` }}
      />
    </span>
  )
}
