import { LoaderCircle } from "lucide-react"
import type { ReactNode } from "react"
import { Link, useParams } from "react-router"

import { isNotFound } from "@/api/client"
import {
  useCheckError,
  useLatestScan,
  useMeta,
  useRunCheck,
  useRunningCheck,
  useStoredCheck,
} from "@/api/queries"
import type { Check } from "@/api/types"
import { SCANNER } from "@/app/sections"
import { LoadState } from "@/components/LoadState"
import { Button } from "@/components/ui/button"
import { formatLocalTime } from "@/lib/format"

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
          {check && <ScannerLink ticker={check.ticker} />}
        </div>
        {/* One line in every state, so that nothing moves when the result arrives. */}
        <p role="status">
          {isRunning ? (
            <>
              <LoaderCircle
                aria-hidden
                className="mr-1.5 inline size-3.5 animate-spin align-[-2px]"
              />
              Checking {ticker}: downloading prices and news, rating the stock,
              writing the check. This takes about ten seconds, longer with an AI
              model.
            </>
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

/** Leads to the stock in the list of the latest scan, if it is there. */
function ScannerLink({ ticker }: { ticker: string }) {
  const { data: scan } = useLatestScan()
  const has = (rows: { ticker: string }[]) =>
    rows.some((row) => row.ticker === ticker)
  let search: Record<string, string>
  if (scan && has(scan.rows)) search = { stock: ticker }
  else if (scan && has(scan.excluded)) search = { view: "excluded", q: ticker }
  else return null
  return (
    <Link
      to={{
        pathname: SCANNER.path,
        search: new URLSearchParams(search).toString(),
      }}
      className="shrink-0 underline underline-offset-2"
    >
      Open in the Scanner
    </Link>
  )
}
