import { useMemo } from "react"

import type { Backtest, Meta } from "@/api/types"
import { Choice } from "@/components/Choice"
import { Notes } from "@/components/Notes"
import { formatCount, formatSessionDate } from "@/lib/format"
import { PlanTests } from "@/features/plans/PlanTests"
import { useUrlView } from "@/lib/useUrlView"
import { cn } from "@/lib/utils"

import { columnsFor } from "./columns"
import { RatingCheckSummary } from "./RatingCheckSummary"
import { scaleOf } from "./scale"
import { findCheck, referenceRows, rowsFor, sortRows } from "./statistics"
import { StatisticsTable } from "./StatisticsTable"
import { horizonsOf, KINDS, sortedBy, viewFromUrl, viewToUrl } from "./view"

const SUBJECT_KIND = {
  signals: "signal",
  groups: "groups",
  ratings: "band",
  // They have a test of their own.
  plans: null,
} as const

/** The backtest page: what to show, the tables, and what to keep in mind. */
export function BacktestTables({
  backtest,
  meta,
}: {
  backtest: Backtest
  meta: Meta
}) {
  const [view, onChange] = useUrlView(
    (params) => viewFromUrl(params, backtest, meta),
    (shown) => viewToUrl(shown, backtest)
  )
  const { kind, horizon, regime, strategy, sortBy, descending } = view
  const { definition } = backtest
  const columns = useMemo(
    () => columnsFor(definition.benchmark),
    [definition.benchmark]
  )
  const all = useMemo(
    () => rowsFor(backtest, horizon, regime),
    [backtest, horizon, regime]
  )

  const references = referenceRows(all)
  const inKind = all.filter(
    ({ subject }) => subject.kind === SUBJECT_KIND[kind]
  )
  // Of the many combinations, only those that occurred.
  const listed =
    kind === "groups"
      ? inKind.filter(({ statistic }) => statistic.cases > 0)
      : inKind
  const warnings =
    kind === "signals"
      ? all.filter(({ subject }) => subject.kind === "warning")
      : []
  const warningKind = meta.sign_kinds.find(({ id }) => id === "warning")
  const shown = [...references, ...listed, ...warnings].map(
    ({ statistic }) => statistic
  )
  const rows =
    sortBy === null && kind === "groups"
      ? sortRows(listed, "cases", true)
      : sortRows(listed, sortBy, descending)

  const table = {
    columns,
    references,
    // One scale per column, also across the tables of the ratings.
    scales: Object.fromEntries(
      columns
        .filter(({ hasBar }) => hasBar)
        .map(({ id }) => [id, scaleOf(shown.map((entry) => entry[id]))])
    ),
    sortBy,
    descending,
    onSort: (column: (typeof columns)[number]["id"]) => {
      onChange(sortedBy(view, column))
    },
    tooFewCases: backtest.too_few_cases,
    meta,
  }

  return (
    <div
      className={cn(
        "flex flex-col gap-3",
        // The long tables scroll by themselves, so that the notes stay in view.
        kind !== "ratings" && kind !== "plans" && "h-full min-h-120"
      )}
    >
      <section
        aria-label="What to show"
        className="flex flex-wrap items-center gap-x-4 gap-y-2"
      >
        <Choice
          label="Show"
          options={KINDS}
          value={kind}
          onChange={(chosen) => {
            onChange({
              kind: chosen,
              // The horizon of a rating may be one that the others have no figures for.
              horizon: horizonsOf(chosen, backtest).includes(horizon)
                ? horizon
                : definition.default_horizon,
              sortBy: null,
              descending: true,
            })
          }}
        />
        {kind === "plans" ? (
          strategy !== null && (
            <Choice
              label="Strategy"
              options={meta.strategies}
              value={strategy}
              onChange={(chosen) => {
                onChange({ strategy: chosen })
              }}
            />
          )
        ) : (
          <>
            {" "}
            <div className="flex items-center gap-1.5">
              <span className="text-muted-foreground">Sessions</span>
              <Choice
                label="Sessions"
                options={horizonsOf(kind, backtest).map((sessions) => ({
                  id: String(sessions),
                  name: String(sessions),
                }))}
                value={String(horizon)}
                onChange={(sessions) => {
                  onChange({ horizon: Number(sessions) })
                }}
              />
            </div>
            <Choice
              label="Days"
              options={backtest.regimes}
              value={regime}
              onChange={(chosen) => {
                onChange({ regime: chosen })
              }}
            />
          </>
        )}
      </section>
      {kind === "plans" ? (
        <PlanTests strategy={strategy} meta={meta} />
      ) : (
        <>
          <p className="text-muted-foreground">
            As of{" "}
            <time dateTime={backtest.as_of} className="text-foreground">
              {formatSessionDate(backtest.as_of)}
            </time>
            , preset <span className="text-foreground">{backtest.preset}</span>.
            A case is one stock on one day. Entry at the next session&apos;s
            open, exit at the close {horizon} sessions after that day.
          </p>
          {kind === "ratings" ? (
            <div className="grid gap-x-4 gap-y-5 min-[1500px]:grid-cols-2">
              {meta.strategies.map(({ id, name }) => {
                const check = findCheck(backtest, id, horizon, regime)
                const bands = rows.filter(
                  ({ subject }) => subject.strategy === id
                )
                return (
                  <section
                    key={id}
                    aria-label={name}
                    className="flex min-w-0 flex-col gap-2"
                  >
                    <h2 className="text-sm font-semibold">{name}</h2>
                    {check ? (
                      <RatingCheckSummary check={check} />
                    ) : (
                      <p>
                        Not checked at {horizon} sessions. This rating is meant
                        for {definition.check_horizons[id]?.join(" and ")}.
                      </p>
                    )}
                    {bands.length > 0 && (
                      <StatisticsTable
                        label={`Rating bands of ${name}`}
                        subjectHeading="Rating"
                        rows={bands}
                        {...table}
                      />
                    )}
                  </section>
                )
              })}
            </div>
          ) : (
            <StatisticsTable
              label={kind === "signals" ? "Signals" : "Signal groups"}
              subjectHeading={
                kind === "signals" ? "Signal" : "Groups with an active signal"
              }
              rows={rows}
              morePart={
                warningKind && {
                  ...warningKind,
                  rows: sortRows(warnings, sortBy, descending),
                }
              }
              {...table}
            />
          )}
          {kind === "groups" && (
            <p>
              {formatCount(inKind.length - listed.length)} of{" "}
              {formatCount(inKind.length)} combinations never occurred on these
              days.
            </p>
          )}
          <Notes notes={backtest.notes} />
        </>
      )}
    </div>
  )
}
