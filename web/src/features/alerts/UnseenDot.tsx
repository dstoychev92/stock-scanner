/** The mark of what the user has not marked as seen. */
export function UnseenDot() {
  return (
    <span
      title="Not marked as seen"
      className="inline-block size-1.5 shrink-0 rounded-full bg-foreground"
    >
      <span className="sr-only">Not marked as seen</span>
    </span>
  )
}
