import type { ReactNode } from "react"
import { Link } from "react-router"

import { useAlerts, useMarkAllAlertsSeen } from "@/api/queries"
import type { Alerts, Meta } from "@/api/types"
import { PORTFOLIO } from "@/app/sections"
import { Choice } from "@/components/Choice"
import { FilterSelect } from "@/components/FilterSelect"
import { LoadState } from "@/components/LoadState"
import { Notes } from "@/components/Notes"
import { Button } from "@/components/ui/button"
import { DateText } from "@/features/portfolio/DateText"
import { formatCount } from "@/lib/format"

import { AlertItem } from "./AlertItem"
import { AlertRules } from "./AlertRules"
import { NotCheckedLines } from "./NotCheckedLines"
import { StockBlock } from "./StockBlock"
import { alertsByStock, allAlerts, isShown, sortStocks } from "./stocks"
import { useUnseenAtFirst } from "./useUnseenAtFirst"
import type { AlertsView } from "./view"

const ALL_LEVELS = "all"

interface ListProps {
  /** The switch between the lists of the page. */
  choice: ReactNode
  meta: Meta
  view: AlertsView
  onChange: (change: Partial<AlertsView>) => void
}

/** The current alerts, by stock. */
export function CurrentAlerts(props: ListProps) {
  const { data: alerts, error } = useAlerts()
  if (alerts) return <Loaded alerts={alerts} {...props} />
  return (
    <>
      {props.choice}
      <LoadState
        error={error}
        loadingTitle="Loading the alerts"
        failedTitle="The alerts could not be loaded"
      />
    </>
  )
}

function Loaded({
  alerts,
  choice,
  meta,
  view,
  onChange,
}: ListProps & { alerts: Alerts }) {
  const unseen = useUnseenAtFirst(allAlerts(alerts), view.alsoSeen)
  const stocks = alertsByStock(alerts)
  const { market } = alerts
  const isMarketShown = market !== null && isShown(market, view, unseen)
  const shown = sortStocks(
    stocks,
    unseen,
    meta.alert_levels.map(({ id }) => id)
  )
    .map((stock) => ({
      stock,
      alerts: stock.alerts.filter((alert) => isShown(alert, view, unseen)),
    }))
    .filter((entry) => entry.alerts.length > 0)
  const isFiltered =
    view.level !== null || view.stock !== null || !view.alsoSeen
  // Those of the other stocks stand with their alerts.
  const quiet = alerts.not_checked.filter(
    ({ ticker }) => !stocks.some((stock) => stock.ticker === ticker)
  )

  return (
    <div className="flex flex-col gap-4">
      <Head alerts={alerts} choice={choice} meta={meta} />
      {alerts.notice !== null && (
        <p className="border-l-4 py-0.5 pl-3">{alerts.notice}</p>
      )}
      {alerts.empty_text !== null ? (
        <p>
          {alerts.empty_text}{" "}
          {!alerts.has_positions && (
            <Link to={PORTFOLIO.path} className="underline underline-offset-2">
              Open the Portfolio
            </Link>
          )}
        </p>
      ) : (
        <>
          <Filters
            meta={meta}
            view={view}
            onChange={onChange}
            tickers={stocks.map(({ ticker }) => ticker).toSorted()}
          />
          {isMarketShown && (
            <section aria-label={market.name} className="border-y py-1">
              <h3 className="pt-1 font-semibold">{market.name}</h3>
              <ul>
                <AlertItem alert={market} />
              </ul>
            </section>
          )}
          {shown.length > 0 && (
            <div className="divide-y border-y">
              {shown.map(({ stock, alerts: own }) => (
                <StockBlock key={stock.ticker} stock={stock} alerts={own} />
              ))}
            </div>
          )}
          {!isMarketShown && shown.length === 0 && (
            <p className="flex items-center gap-3">
              No current alert matches the filters.
              {isFiltered && (
                <Button
                  size="xs"
                  variant="outline"
                  onClick={() => {
                    onChange({ level: null, stock: null, alsoSeen: true })
                  }}
                >
                  Show all
                </Button>
              )}
            </p>
          )}
        </>
      )}
      {quiet.length > 0 && !isFiltered && <WithoutAlert entries={quiet} />}
      <AlertRules rules={alerts.rules} meta={meta} />
      <NotCheckedLines
        entries={alerts.not_checked_for_all}
        label="Not checked for any stock"
      />
      <Notes notes={alerts.notes} />
    </div>
  )
}

/** Of which scan the alerts are, and how many are not marked as seen. */
function Head({
  alerts,
  choice,
  meta,
}: {
  alerts: Alerts
  choice: ReactNode
  meta: Meta
}) {
  const markAll = useMarkAllAlertsSeen()
  const { counts, checked_on: checkedOn } = alerts
  return (
    <header className="flex flex-col gap-2">
      <div className="flex min-h-7 flex-wrap items-center gap-x-6 gap-y-2">
        <h2 className="text-base font-semibold">Alerts</h2>
        {choice}
        {checkedOn !== null && (
          <p className="text-muted-foreground">
            As of the scan of <DateText date={checkedOn} />
          </p>
        )}
        {alerts.empty_text === null && (
          <dl
            aria-label="Not marked as seen"
            className="flex items-baseline gap-x-4"
          >
            <Count name="Not marked as seen" value={counts.unseen} />
            {meta.alert_levels.map(({ id, name }) => (
              <Count key={id} name={name} value={counts.by_level[id] ?? 0} />
            ))}
          </dl>
        )}
        {counts.unseen > 0 && (
          <Button
            size="sm"
            variant="outline"
            disabled={markAll.isPending}
            onClick={() => {
              markAll.mutate()
            }}
          >
            Mark all as seen
          </Button>
        )}
      </div>
      {markAll.error && (
        <p role="alert" className="border-l-4 border-destructive py-0.5 pl-3">
          The marks could not be changed. {markAll.error.message}
        </p>
      )}
    </header>
  )
}

function Count({ name, value }: { name: string; value: number }) {
  return (
    <div className="flex gap-1.5">
      <dt className="text-muted-foreground">{name}</dt>
      <dd className="font-medium tabular-nums">{formatCount(value)}</dd>
    </div>
  )
}

function Filters({
  meta,
  view,
  onChange,
  tickers,
}: Omit<ListProps, "choice"> & { tickers: string[] }) {
  return (
    <section
      aria-label="Filters"
      className="flex flex-wrap items-center gap-x-4 gap-y-2"
    >
      <Choice
        label="Level"
        options={[{ id: ALL_LEVELS, name: "All" }, ...meta.alert_levels]}
        value={view.level ?? ALL_LEVELS}
        onChange={(id) => {
          onChange({ level: id === ALL_LEVELS ? null : id })
        }}
      />
      <FilterSelect
        label="Stock"
        all="All stocks"
        parts={[{ options: tickers.map((id) => ({ id, name: id })) }]}
        value={view.stock}
        onChange={(stock) => {
          onChange({ stock })
        }}
      />
      <label className="flex cursor-pointer items-center gap-1.5">
        <input
          type="checkbox"
          role="switch"
          checked={view.alsoSeen}
          onChange={(event) => {
            onChange({ alsoSeen: event.target.checked })
          }}
          className="size-3.5 accent-foreground"
        />
        Also seen ones
      </label>
    </section>
  )
}

/** What could not be checked for the held stocks that have no current alert. */
function WithoutAlert({ entries }: { entries: Alerts["not_checked"] }) {
  const tickers = [...new Set(entries.map(({ ticker }) => ticker))]
  return (
    <section aria-label="Stocks without a current alert">
      <h3 className="text-muted-foreground">
        Stocks without a current alert, for which some rules could not be
        checked
      </h3>
      <ul className="flex flex-col gap-1 pt-1">
        {tickers.map((ticker) => (
          <li key={ticker} className="flex gap-3">
            <span className="w-14 shrink-0 font-semibold">{ticker}</span>
            <NotCheckedLines
              entries={entries.filter((entry) => entry.ticker === ticker)}
            />
          </li>
        ))}
      </ul>
    </section>
  )
}
