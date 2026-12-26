import type { ReactNode } from "react"

import type {
  DescribedName,
  Learning,
  LearningEvidence,
  LearningSide,
} from "@/api/types"
import { Hint } from "@/components/Hint"
import {
  DASH,
  formatCount,
  formatDifference,
  formatMeanReturn,
  formatUncertainty,
} from "@/lib/format"
import { cn } from "@/lib/utils"

const CELL = "border-b px-2 py-1 align-baseline"
const NUMBER = cn(CELL, "text-right whitespace-nowrap tabular-nums")
const HEAD = "px-2 py-1 font-medium"
// Where another group of columns begins.
const FIRST = "border-l pl-3"

export interface EvidenceRow {
  id: string | number
  /** What the figures are about. */
  name: ReactNode
  weight: ReactNode
  evidence: LearningEvidence
  /** What follows from them. */
  result: ReactNode
}

interface EvidenceTableProps {
  label: string
  nameHeading: string
  weightHeading: string
  resultHeading: string
  rows: EvidenceRow[]
  texts: Learning["texts"]
}

/** What followed where a part was on and where it was off: live, and in the backtest. */
export function EvidenceTable({
  label,
  nameHeading,
  weightHeading,
  resultHeading,
  rows,
  texts,
}: EvidenceTableProps) {
  return (
    <div className="max-w-full overflow-x-auto border-y">
      <table aria-label={label} className="border-separate border-spacing-0">
        <thead>
          <tr>
            <td colSpan={2} />
            <th
              scope="colgroup"
              colSpan={6}
              className={cn(HEAD, FIRST, "pb-0 text-left")}
            >
              Live
            </th>
            <th
              scope="colgroup"
              colSpan={4}
              className={cn(HEAD, FIRST, "pb-0 text-left")}
            >
              Backtest
            </th>
            <td className={FIRST} />
          </tr>
          <tr className="align-bottom [&>th]:border-b">
            <th scope="col" className={cn(HEAD, "w-44 text-left")}>
              {nameHeading}
            </th>
            <th scope="col" className={cn(HEAD, "text-right")}>
              {weightHeading}
            </th>
            <Head className={FIRST}>Cases on</Head>
            <Head>Return on</Head>
            <Head>Cases off</Head>
            <Head>Return off</Head>
            <Head>
              <Hint
                text={texts.judged_difference.description}
                className="text-right"
              >
                {texts.judged_difference.name}
              </Hint>
            </Head>
            <Head>Scan dates</Head>
            <Head className={FIRST}>Return on</Head>
            <Head>Return off</Head>
            <Head>Difference</Head>
            <Head>Years with this sign</Head>
            <th scope="col" className={cn(HEAD, FIRST, "text-left")}>
              {resultHeading}
            </th>
          </tr>
        </thead>
        {/* The frame has the last line. */}
        <tbody className="[&>tr:last-child>*]:border-b-0">
          {rows.map(({ id, name, weight, evidence, result }) => (
            <tr key={id}>
              <th scope="row" className={cn(CELL, "text-left font-normal")}>
                {name}
              </th>
              <td className={NUMBER}>{weight}</td>
              <Figures evidence={evidence} texts={texts} />
              <td className={cn(CELL, FIRST)}>{result}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function Head({
  children,
  className,
}: {
  children: ReactNode
  className?: string
}) {
  return (
    <th scope="col" className={cn(HEAD, "text-right", className)}>
      {children}
    </th>
  )
}

function Figures({
  evidence,
  texts,
}: {
  evidence: LearningEvidence
  texts: Learning["texts"]
}) {
  const { live, live_dates: dates, backtest } = evidence
  const { live_judged_difference: judged, live_standard_error: error } =
    evidence
  const isFewDates = dates > 0 && !evidence.enough_dates
  return (
    <>
      <Side side={live.on} mark={texts.too_few_cases} className={FIRST} />
      <Side side={live.off} mark={texts.too_few_cases} />
      <td className={cn(NUMBER, isFewDates && "text-muted-foreground")}>
        {formatDifference(judged)}
        {error !== null && ` ${formatUncertainty(error)}`}
      </td>
      <td className={cn(NUMBER, isFewDates && "text-muted-foreground")}>
        {formatCount(dates)}
        {isFewDates && <FewMark mark={texts.too_few_dates} />}
      </td>
      <td className={cn(NUMBER, FIRST)}>
        {formatMeanReturn(backtest?.overall.on.mean_return_percent ?? null)}
      </td>
      <td className={NUMBER}>
        {formatMeanReturn(backtest?.overall.off.mean_return_percent ?? null)}
      </td>
      <td className={NUMBER}>
        {formatDifference(backtest?.overall.difference_points ?? null)}
      </td>
      <td className={NUMBER}>
        {backtest
          ? `${formatCount(backtest.good_years)} of ${formatCount(backtest.counted_years)}`
          : DASH}
      </td>
    </>
  )
}

/** The cases of a side and their mean return. Without any case the dash says enough. */
function Side({
  side,
  mark,
  className,
}: {
  side: LearningSide
  mark: DescribedName
  className?: string
}) {
  const isFew = side.cases > 0 && !side.enough_cases
  const muted = isFew && "text-muted-foreground"
  return (
    <>
      <td className={cn(NUMBER, className, muted)}>
        {formatCount(side.cases)}
        {isFew && <FewMark mark={mark} />}
      </td>
      <td className={cn(NUMBER, muted)}>
        {formatMeanReturn(side.mean_return_percent)}
      </td>
    </>
  )
}

function FewMark({ mark }: { mark: DescribedName }) {
  return (
    <span className="block text-xs italic">
      <Hint text={mark.description}>{mark.name}</Hint>
    </span>
  )
}
