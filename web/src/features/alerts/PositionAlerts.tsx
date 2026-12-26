import { Link } from "react-router"

import { useAlerts } from "@/api/queries"
import { ALERTS } from "@/app/sections"
import { Notes } from "@/components/Notes"
import { PageSection } from "@/components/PageSection"

import { AlertItem } from "./AlertItem"
import { NotCheckedLines } from "./NotCheckedLines"
import { alertsByStock } from "./stocks"
import { viewToUrl } from "./view"

/** The current alerts of one held stock, on the page of its position. */
export function PositionAlerts({ ticker }: { ticker: string }) {
  return (
    <PageSection text={{ name: "Alerts" }}>
      <Content ticker={ticker} />
    </PageSection>
  )
}

function Content({ ticker }: { ticker: string }) {
  const { data: alerts, error } = useAlerts()
  if (!alerts) {
    return error ? (
      <p role="alert" className="text-muted-foreground">
        The alerts could not be loaded. {error.message}
      </p>
    ) : (
      <p className="text-muted-foreground">Loading the alerts…</p>
    )
  }
  const own = alertsByStock(alerts).find((stock) => stock.ticker === ticker)
  const log = viewToUrl({
    list: "log",
    level: null,
    alsoSeen: true,
    stock: ticker,
  }).toString()
  return (
    <div className="flex w-full flex-col gap-1.5">
      {alerts.notice !== null && (
        <p className="border-l-4 py-0.5 pl-3">{alerts.notice}</p>
      )}
      {own ? (
        <ul aria-label={`Alerts of ${ticker}`} className="divide-y border-y">
          {own.alerts.map((alert) => (
            <AlertItem key={alert.id} alert={alert} />
          ))}
        </ul>
      ) : (
        <p>This stock has no current alert.</p>
      )}
      <NotCheckedLines
        entries={[
          ...alerts.not_checked.filter((entry) => entry.ticker === ticker),
          ...alerts.not_checked_for_all,
        ]}
      />
      <p>
        <Link
          to={{ pathname: ALERTS.path, search: log }}
          className="underline underline-offset-2"
        >
          All logged alerts of {ticker}
        </Link>
      </p>
      <Notes notes={alerts.notes} />
    </div>
  )
}
