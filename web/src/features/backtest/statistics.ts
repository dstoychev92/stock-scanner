/** Finds the statistics to show and puts them in order. Computes none. */

import type {
  Backtest,
  RatingCheck,
  Regime,
  Statistic,
  Subject,
  SubjectRef,
  TimingVariant,
} from "@/api/types"

import type { ColumnId } from "./columns"

/** One row of a table. */
export interface SubjectRow {
  subject: Subject
  statistic: Statistic
}

/** The rows of a backtest for one horizon and regime, in the order of the API. */
export function rowsFor(
  backtest: Backtest,
  horizon: number,
  regime: Regime
): SubjectRow[] {
  const subjects = new Map(
    backtest.subjects.map((subject) => [subjectId(subject), subject])
  )
  return backtest.statistics.flatMap((statistic) => {
    const subject = subjects.get(subjectId(statistic.subject))
    return subject &&
      statistic.horizon === horizon &&
      statistic.regime === regime
      ? [{ subject, statistic }]
      : []
  })
}

export function subjectId({ kind, key }: SubjectRef): string {
  return `${kind}/${key}`
}

/** The baseline and the benchmark, which every other row is compared with. */
export function referenceRows(rows: SubjectRow[]): SubjectRow[] {
  return (["baseline", "benchmark"] as const).flatMap((kind) =>
    rows.filter(({ subject }) => subject.kind === kind)
  )
}

/** Rows without enough cases come last in either direction, after those without the value. */
export function sortRows(
  rows: SubjectRow[],
  column: ColumnId | null,
  descending: boolean
): SubjectRow[] {
  const value = ({ statistic }: SubjectRow) =>
    column === null ? 0 : statistic[column]
  const place = (row: SubjectRow) => {
    if (!row.statistic.enough_cases) return 2
    return value(row) === null ? 1 : 0
  }
  return rows.toSorted((one, other) => {
    const difference = (value(one) ?? 0) - (value(other) ?? 0)
    return place(one) - place(other) || (descending ? -difference : difference)
  })
}

export function findCheck(
  backtest: Backtest,
  variant: TimingVariant,
  horizon: number,
  regime: Regime
): RatingCheck | undefined {
  return backtest.checks.find(
    (check) =>
      check.variant === variant &&
      check.horizon === horizon &&
      check.regime === regime
  )
}
