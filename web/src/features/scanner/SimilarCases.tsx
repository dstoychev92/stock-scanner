import { Link } from "react-router"

import { isNotFound } from "@/api/client"
import { useLatestBacktest } from "@/api/queries"
import type {
  Backtest,
  Explanation,
  Meta,
  Regime,
  Scan,
  ScanRow,
} from "@/api/types"
import { BACKTEST } from "@/app/sections"
import { Choice } from "@/components/Choice"
import { BacktestNotes } from "@/features/backtest/BacktestNotes"
import { type ColumnId, columnsFor, isCount } from "@/features/backtest/columns"
import {
  referenceRows,
  rowsFor,
  type SubjectRow,
  subjectId,
} from "@/features/backtest/statistics"
import { SubjectName } from "@/features/backtest/SubjectName"
import { ALL_DAYS } from "@/features/backtest/view"
import { DASH } from "@/lib/format"
import { cn } from "@/lib/utils"

import { ExplainedText } from "./ExplainedText"

const WIDTHS: Partial<Record<ColumnId, string>> = {
  cases: "w-17",
  mean_return: "w-13",
  mean_over_baseline: "w-14",
  mean_excess_return: "w-13",
  positive_share: "w-13",
  mean_drop: "w-14",
}

/** Which past cases count. It stays the same from one stock to the next. */
export interface CasesView {
  /** In sessions; null for the default. */
  horizon: number | null
  /** Only days with a market like today's. */
  likeToday: boolean
}

interface SimilarCasesProps {
  row: ScanRow
  scan: Scan
  meta: Meta
  explanation: Explanation | null
  view: CasesView
  onChange: (view: CasesView) => void
}

/** What happened after past days that were like this stock's today. */
export function SimilarCases(props: SimilarCasesProps) {
  const { explanation, meta } = props
  const { data: backtest, error } = useLatestBacktest()
  let content = <p className="text-muted-foreground">Loading the backtest…</p>
  if (backtest) {
    content = <Cases backtest={backtest} {...props} />
  } else if (isNotFound(error)) {
    content = (
      <p className="text-muted-foreground">
        No backtest is stored yet. The next scan run stores one.
      </p>
    )
  } else if (error) {
    content = (
      <p role="alert" className="text-muted-foreground">
        The backtest could not be loaded. {error.message}
      </p>
    )
  }
  return (
    <section
      aria-label="After similar past cases"
      className="flex flex-col gap-2"
    >
      <h3 className="font-semibold">After similar past cases</h3>
      {explanation && (
        <ExplainedText explanation={explanation} meta={meta}>
          <p>{explanation.what_to_expect}</p>
        </ExplainedText>
      )}
      {content}
    </section>
  )
}

function Cases({
  backtest,
  row,
  scan,
  meta,
  view,
  onChange,
}: SimilarCasesProps & { backtest: Backtest }) {
  const { definition } = backtest
  const horizon = view.horizon ?? definition.default_horizon
  const today = backtest.regimes.find(({ id }) => id === scan.market_regime)
  const regime: Regime = view.likeToday && today ? today.id : ALL_DAYS
  const allDays = backtest.regimes.find(({ id }) => id === ALL_DAYS)

  const rows = rowsFor(backtest, horizon, regime)
  const byId = new Map(rows.map((entry) => [subjectId(entry.subject), entry]))
  // The settings may have changed since the backtest was stored.
  const own = row.backtest_subjects.flatMap(
    (subject) => byId.get(subjectId(subject)) ?? []
  )
  const baseline = referenceRows(rows).filter(
    ({ subject }) => subject.kind === "baseline"
  )
  const columns = columnsFor(definition.benchmark).filter(
    ({ id }) => WIDTHS[id] !== undefined
  )

  return (
    <>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
        <div className="flex items-center gap-1.5">
          <span className="text-muted-foreground">Sessions</span>
          <Choice
            label="Sessions"
            options={definition.horizons.map((sessions) => ({
              id: String(sessions),
              name: String(sessions),
            }))}
            value={String(horizon)}
            onChange={(sessions) => {
              onChange({ ...view, horizon: Number(sessions) })
            }}
          />
        </div>
        {today && allDays && (
          <Choice
            label="Days"
            options={[
              { id: allDays.id, name: allDays.name },
              { id: today.id, name: today.today_name },
            ]}
            value={regime}
            onChange={(chosen) => {
              onChange({ ...view, likeToday: chosen === today.id })
            }}
          />
        )}
      </div>
      <table
        aria-label="After similar past cases"
        className="w-full table-fixed border-y text-xs"
      >
        <thead>
          <tr className="border-b">
            <th scope="col" className="py-1 pl-1.5 text-left font-medium">
              Case
            </th>
            {columns.map(({ id, name }) => (
              <th
                key={id}
                scope="col"
                className={cn(
                  "py-1 pl-1.5 text-right leading-4 font-medium",
                  WIDTHS[id]
                )}
              >
                {name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y">
          {[...baseline, ...own].map((entry) => (
            <CaseRow
              key={subjectId(entry.subject)}
              entry={entry}
              columns={columns}
              tooFewCases={backtest.too_few_cases}
              meta={meta}
            />
          ))}
        </tbody>
      </table>
      <p className="text-xs text-muted-foreground">
        The bands are those of the timing ratings. {meta.buy_rating.check_scope}
      </p>
      <BacktestNotes notes={backtest.notes} />
      <Link
        to={BACKTEST.path}
        className="self-start underline underline-offset-2"
      >
        All statistics
      </Link>
    </>
  )
}

interface CaseRowProps {
  entry: SubjectRow
  columns: ReturnType<typeof columnsFor>
  tooFewCases: string
  meta: Meta
}

function CaseRow({ entry, columns, tooFewCases, meta }: CaseRowProps) {
  const { subject, statistic } = entry
  const variant = meta.variants.find(({ id }) => id === subject.variant)
  const shown = statistic.enough_cases
    ? columns
    : columns.filter(({ id }) => isCount(id))
  return (
    <tr className={cn(subject.kind === "baseline" && "bg-muted")}>
      <th scope="row" className="py-1 pl-1.5 text-left font-normal">
        {variant && `${variant.name} `}
        <SubjectName subject={subject} meta={meta} />
      </th>
      {shown.map(({ id, format }) => {
        const value = statistic[id]
        return (
          <td key={id} className="py-1 pl-1.5 text-right tabular-nums">
            {value === null ? DASH : format(value)}
          </td>
        )
      })}
      {!statistic.enough_cases && (
        <td
          colSpan={columns.length - shown.length}
          className="py-1 pl-4 text-right text-muted-foreground"
        >
          {tooFewCases}
        </td>
      )}
    </tr>
  )
}
