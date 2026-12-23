import { ApiError } from "@/api/client"
import { useLatestScan, useMeta, useReloadFailed } from "@/api/queries"
import { Message } from "@/components/Message"
import { RunScanButton } from "@/components/RunScanButton"
import { Button } from "@/components/ui/button"

import { ScanSummary } from "./ScanSummary"
import { StockBrowser } from "./StockBrowser"

/** The main page: the latest scan, or why there is none to show. */
export function ScannerPage() {
  const scan = useLatestScan()
  const meta = useMeta()
  const reload = useReloadFailed()

  if (scan.data && meta.data) {
    return (
      <div className="flex h-full flex-col gap-3">
        <ScanSummary scan={scan.data} />
        <StockBrowser scan={scan.data} meta={meta.data} />
      </div>
    )
  }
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
  const error = scan.error ?? meta.error
  if (error === null) return <Message title="Loading the latest scan" />
  const unreachable = error instanceof ApiError && error.status === null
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
          error.message
        )}
      </p>
      <Button size="sm" variant="outline" onClick={reload}>
        Try again
      </Button>
    </Message>
  )
}
