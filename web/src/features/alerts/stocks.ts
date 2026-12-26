/** The current alerts by stock, and which of them are shown in which order. */

import type { Alert, AlertLevel, Alerts, AlertsNotChecked } from "@/api/types"

import type { AlertsView } from "./view"

export interface StockAlerts {
  ticker: string
  name: string
  positionId: number | null
  /** The most serious first, as the API sorts them. */
  alerts: Alert[]
  notChecked: AlertsNotChecked[]
}

/** All current alerts, that about the market included. */
export function allAlerts({ market, groups }: Alerts): Alert[] {
  const ofStocks = groups.flatMap((group) => group.alerts)
  return market ? [market, ...ofStocks] : ofStocks
}

/** The stocks with a current alert. */
export function alertsByStock({ groups, not_checked }: Alerts): StockAlerts[] {
  const found = new Map<string, StockAlerts>()
  for (const alert of groups.flatMap((group) => group.alerts)) {
    const { ticker } = alert
    if (ticker === null) continue
    const stock = found.get(ticker)
    if (stock) stock.alerts.push(alert)
    else {
      found.set(ticker, {
        ticker,
        name: alert.name,
        positionId: alert.position_id,
        alerts: [alert],
        notChecked: not_checked.filter((entry) => entry.ticker === ticker),
      })
    }
  }
  return [...found.values()]
}

/** Those with the highest unseen level first, then those with the newest alert. */
export function sortStocks(
  stocks: StockAlerts[],
  unseen: ReadonlySet<Alert["id"]>,
  levels: AlertLevel[]
): StockAlerts[] {
  const place = ({ alerts }: StockAlerts) => {
    const first = alerts.find(({ id }) => unseen.has(id))
    return first ? levels.indexOf(first.level) : levels.length
  }
  const newest = ({ alerts }: StockAlerts) =>
    alerts.reduce(
      (latest, { happened_on: day }) => (day > latest ? day : latest),
      ""
    )
  return stocks.toSorted(
    (a, b) =>
      place(a) - place(b) ||
      newest(b).localeCompare(newest(a)) ||
      a.ticker.localeCompare(b.ticker)
  )
}

/** Whether the filters let an alert through. */
export function isShown(
  alert: Alert,
  { level, alsoSeen, stock }: AlertsView,
  unseen: ReadonlySet<Alert["id"]>
): boolean {
  return (
    (level === null || alert.level === level) &&
    (stock === null || alert.ticker === stock) &&
    (alsoSeen || unseen.has(alert.id))
  )
}
