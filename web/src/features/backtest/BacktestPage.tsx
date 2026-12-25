import { isNotFound } from "@/api/client"
import { useLatestBacktest, useMeta } from "@/api/queries"
import { LoadState } from "@/components/LoadState"
import { Message } from "@/components/Message"

import { BacktestTables } from "./BacktestTables"

/** What happened after past signals and ratings, or why there is nothing to show. */
export function BacktestPage() {
  const backtest = useLatestBacktest()
  const meta = useMeta()

  if (backtest.data && meta.data) {
    return <BacktestTables backtest={backtest.data} meta={meta.data} />
  }
  if (isNotFound(backtest.error)) {
    return (
      <Message title="No backtest to show">
        <p>{backtest.error?.message}</p>
        <p className="text-muted-foreground">
          The next scan run computes the statistics of past signals and ratings
          and stores them.
        </p>
      </Message>
    )
  }
  return (
    <LoadState
      error={backtest.error ?? meta.error}
      loadingTitle="Loading the backtest"
      failedTitle="The backtest could not be loaded"
    />
  )
}
