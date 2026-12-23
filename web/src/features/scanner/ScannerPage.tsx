import { ApiError } from "@/api/client"
import { useLatestScan, useReloadFailed } from "@/api/queries"
import { Message } from "@/components/Message"
import { RunScanButton } from "@/components/RunScanButton"
import { Button } from "@/components/ui/button"

import { ScanSummary } from "./ScanSummary"

/** The main page: the latest scan, or why there is none to show. */
export function ScannerPage() {
  const scan = useLatestScan()
  const reload = useReloadFailed()

  if (scan.data) {
    return (
      <div className="flex flex-col gap-3">
        <ScanSummary scan={scan.data} />
        {/* The ranked table with its filters replaces this block. */}
        <section className="rounded-md border border-dashed px-4 py-10 text-center text-muted-foreground">
          Placeholder: the ranked table of stocks will be here.
        </section>
      </div>
    )
  }
  if (scan.isPending) return <Message title="Loading the latest scan" />
  if (scan.error instanceof ApiError && scan.error.status === 404) {
    return (
      <Message title="No scan yet">
        <p className="text-muted-foreground">
          A scan downloads the missing prices and rates every stock. The first
          one downloads ten years of prices and can take several minutes.
        </p>
        <RunScanButton />
      </Message>
    )
  }
  const unreachable =
    scan.error instanceof ApiError && scan.error.status === null
  return (
    <Message
      isError
      title={
        unreachable
          ? "The app's server does not answer"
          : "The scan could not be loaded"
      }
    >
      <p className="text-muted-foreground">
        {unreachable ? (
          <>
            Start it in the project folder with{" "}
            <code>uv run python -m stock_scanner.cli app</code>, then try again.
          </>
        ) : (
          scan.error.message
        )}
      </p>
      <Button size="sm" variant="outline" onClick={reload}>
        Try again
      </Button>
    </Message>
  )
}
