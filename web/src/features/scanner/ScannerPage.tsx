import { isNotFound } from "@/api/client"
import { useLatestScan, useMeta } from "@/api/queries"
import { LoadState } from "@/components/LoadState"
import { Message } from "@/components/Message"
import { RunScanButton } from "@/components/RunScanButton"

import { StockBrowser } from "./StockBrowser"

/** The main page: the latest scan, or why there is none to show. */
export function ScannerPage() {
  const scan = useLatestScan()
  const meta = useMeta()

  if (scan.data && meta.data) {
    return <StockBrowser scan={scan.data} meta={meta.data} />
  }
  if (isNotFound(scan.error)) {
    return (
      <Message title="No scan to show">
        <p>{scan.error?.message}</p>
        <p className="text-muted-foreground">
          A scan downloads the missing prices and rates every stock. The first
          one downloads ten years of prices and can take several minutes.
        </p>
        <RunScanButton />
      </Message>
    )
  }
  return (
    <LoadState
      error={scan.error ?? meta.error}
      loadingTitle="Loading the latest scan"
      failedTitle="The scan could not be loaded"
    />
  )
}
