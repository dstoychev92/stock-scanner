import type { ReactNode } from "react"
import { useParams } from "react-router"

import { isNotFound } from "@/api/client"
import {
  useCheckError,
  useMeta,
  useRunCheck,
  useRunningCheck,
  useStoredCheck,
} from "@/api/queries"
import type { Check } from "@/api/types"
import { LoadState } from "@/components/LoadState"
import { Button } from "@/components/ui/button"
import { BuyButton } from "@/features/portfolio/record/BuyButton"
import { CompanySection } from "@/features/scanner/CompanySection"
import { ScannerLink } from "@/features/scanner/ScannerLink"
import { formatLocalTime } from "@/lib/format"

import { CheckProgress } from "./CheckProgress"
import { CheckResult } from "./CheckResult"

/**
 * The check of one stock. Opening the page shows the stored check; only a click makes a new one.
 */
export function CheckPage() {
  const ticker = (useParams().ticker ?? "").toUpperCase()
  const meta = useMeta()
  const { data: stored, error: loadError } = useStoredCheck(ticker)
  const running = useRunningCheck()
  const checkError = useCheckError(ticker)
  const run = useRunCheck()

  if (!meta.data || (!stored && loadError)) {
    return (
      <LoadState
        error={meta.error ?? loadError}
        loadingTitle={`Loading the check of ${ticker}`}
        failedTitle="The check could not be loaded"
      />
    )
  }
  const check = stored?.check ?? null
  const isRunning = running === ticker
  const button = (name: string, refresh: boolean) => (
    <Button
      size="sm"
      variant="outline"
      disabled={running !== null}
      onClick={() => {
        run.mutate({ ticker, refresh })
      }}
    >
      {name}
    </Button>
  )
  return (
    // The key puts the check of another stock back at the top, with its lists closed.
    <article
      key={ticker}
      aria-busy={isRunning}
      className="flex min-h-full flex-col gap-4"
    >
      <header className="flex flex-col gap-1">
        {/* As high as the button in it, also before that is there. */}
        <div className="flex min-h-7 items-center gap-3">
          <h2 className="flex min-w-0 items-baseline gap-2">
            <span className="shrink-0 text-base font-semibold">
              Check of {check?.ticker ?? ticker}
            </span>
            {check && (
              <span className="truncate" title={check.name}>
                {check.name} ·{" "}
                <span className="text-muted-foreground">{check.sector}</span>
              </span>
            )}
          </h2>
          {check && button("Refresh", true)}
          {check && <BuyButton ticker={check.ticker} />}
          {check && <ScannerLink ticker={check.ticker} />}
        </div>
        {/* One line in every state, so that nothing moves when the result arrives. */}
        <p role="status">
          {isRunning ? (
            <CheckProgress ticker={ticker} />
          ) : check ? (
            <Origin check={check} />
          ) : checkError ? null : (
            (stored?.empty ?? `Loading the check of ${ticker}…`)
          )}
        </p>
        {!isRunning && checkError && (
          <p role="alert" className="text-destructive">
            {checkError.message}
          </p>
        )}
        {!isRunning && stored && !check && !isNotFound(checkError) && (
          <div className="pt-1">{button("Check now", false)}</div>
        )}
      </header>
      {/* Not for a ticker that does not exist. */}
      {!isNotFound(checkError) && (
        <CompanySection ticker={ticker} meta={meta.data} isWide />
      )}
      {check && <CheckResult check={check} meta={meta.data} />}
    </article>
  )
}

function Origin({ check }: { check: Check }): ReactNode {
  return (
    <>
      Checked{" "}
      <time dateTime={check.checked_at} className="font-medium tabular-nums">
        {formatLocalTime(check.checked_at)}
      </time>{" "}
      (your time). {check.origin_text}
    </>
  )
}
