import type { ReactNode } from "react"

import { useAlertLog } from "@/api/queries"
import type { AlertLog } from "@/api/types"
import { FilterSelect } from "@/components/FilterSelect"
import { LoadState } from "@/components/LoadState"
import { Notes } from "@/components/Notes"
import { PageSection } from "@/components/PageSection"

import { AfterFigures } from "./AfterFigures"
import { AlertLogTable } from "./AlertLogTable"
import type { AlertsView } from "./view"

interface LogProps {
  /** The switch between the lists of the page. */
  choice: ReactNode
  view: AlertsView
  onChange: (change: Partial<AlertsView>) => void
}

/** Every alert that was ever logged, and what the price did after them. */
export function AlertLogSections({ choice, view, onChange }: LogProps) {
  const { data: log, error } = useAlertLog()
  return (
    <div className="flex flex-col gap-6">
      <header className="flex min-h-7 items-center gap-6">
        <h2 className="text-base font-semibold">Alerts</h2>
        {choice}
      </header>
      {log ? (
        <Loaded log={log} view={view} onChange={onChange} />
      ) : (
        <LoadState
          error={error}
          loadingTitle="Loading the log of alerts"
          failedTitle="The log of alerts could not be loaded"
        />
      )}
    </div>
  )
}

function Loaded({
  log,
  view: { stock },
  onChange,
}: Omit<LogProps, "choice"> & { log: AlertLog }) {
  const { entries, figures, notes, empty_text: empty } = log
  const tickers = [
    ...new Set(entries.flatMap(({ alert }) => alert.ticker ?? [])),
  ].toSorted()
  const shown =
    stock === null
      ? entries
      : entries.filter(({ alert }) => alert.ticker === stock)
  return (
    <>
      {empty !== null ? (
        <p className="border-l-4 py-0.5 pl-3">{empty}</p>
      ) : (
        <>
          <PageSection
            text={{ name: "What the price did afterwards" }}
            about="by alert, over all stocks"
          >
            <AfterFigures figures={figures} />
          </PageSection>
          <PageSection text={{ name: "Logged alerts" }}>
            <FilterSelect
              label="Stock"
              all="All stocks"
              parts={[{ options: tickers.map((id) => ({ id, name: id })) }]}
              value={stock}
              onChange={(chosen) => {
                onChange({ stock: chosen })
              }}
            />
            {shown.length > 0 ? (
              <AlertLogTable label="Logged alerts" entries={shown} />
            ) : (
              <p>No alert of this stock is logged.</p>
            )}
          </PageSection>
        </>
      )}
      <Notes notes={notes} />
    </>
  )
}
