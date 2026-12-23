import { ApiError } from "@/api/client"
import { useReloadFailed } from "@/api/queries"
import { Message } from "@/components/Message"
import { Button } from "@/components/ui/button"

interface LoadStateProps {
  /** Why loading failed; null while it goes on. */
  error: Error | null
  loadingTitle: string
  failedTitle: string
}

/** Stands in for a page whose data is loading or could not be loaded. */
export function LoadState({
  error,
  loadingTitle,
  failedTitle,
}: LoadStateProps) {
  const reload = useReloadFailed()
  if (error === null) return <Message title={loadingTitle} />
  const unreachable = error instanceof ApiError && error.status === null
  return (
    <Message
      isError
      title={unreachable ? "The app's server does not answer" : failedTitle}
    >
      <p className="text-muted-foreground">
        {unreachable ? (
          <>
            Start it in the project folder with{" "}
            <code>uv run python -m stock_scanner.cli app</code>, then try again.
          </>
        ) : (
          error.message
        )}
      </p>
      <Button size="sm" variant="outline" onClick={reload}>
        Try again
      </Button>
    </Message>
  )
}
