import type {
  Learning,
  LearningReview,
  LearningSummary,
  WeightProposal,
} from "@/api/types"
import { SideBySideTable } from "@/features/trackRecord/SideBySideTable"
import { fewCasesOf } from "@/features/trackRecord/fewCases"
import {
  DASH,
  formatAdjustment,
  formatCount,
  formatMeanReturn,
  formatSessionDate,
  formatShare,
} from "@/lib/format"
import { cn } from "@/lib/utils"

import { Part } from "./Part"

type Strategy = WeightProposal["strategy"]

/** How the scored outlooks of AI models did by category, and the largest misses. */
export function OutlookSummary({
  learning,
  review,
}: {
  learning: Learning
  review: LearningReview
}) {
  const { texts } = learning
  const { summary } = review
  // The notice about samples stands with them.
  const hasSample = learning.lesson_proposals.some((own) => own.is_sample)
  return (
    <>
      <Part name={texts.outlooks.name} description={texts.outlooks.description}>
        <p>
          {summary.text} {!hasSample && review.lessons_text}
        </p>
        {summary.categories.length > 0 && (
          <Categories learning={learning} summary={summary} />
        )}
      </Part>
      {summary.largest_misses.length > 0 && (
        <Part name={texts.misses.name} description={texts.misses.description}>
          <Misses label={texts.misses.name} misses={summary.largest_misses} />
        </Part>
      )}
    </>
  )
}

function Categories({
  learning: { texts, weights },
  summary: { categories },
}: {
  learning: Learning
  summary: LearningSummary
}) {
  const names = (ids: Strategy[]) =>
    ids
      .map(
        (id) =>
          weights.find(({ strategy }) => strategy === id)?.strategy_name ?? id
      )
      .join(", ") || DASH
  return (
    <SideBySideTable
      label={texts.outlooks.name}
      rowHeading="Category"
      rows={categories.map(({ kind_name: kind, name }) => `${kind}: ${name}`)}
      sides={[{ name: null, values: categories }]}
      columns={[
        {
          name: "Cases",
          cell: ({ cases }) => formatCount(cases),
          className: "w-16",
        },
        {
          name: "Came true",
          cell: ({ true_share: share }) => formatShare(share),
          className: "w-24",
        },
        {
          name: "Mean stated",
          cell: ({ mean_probability: mean }) => formatShare(mean),
          className: "w-28",
        },
        {
          name: "News helped",
          hint: "The strategies whose rating ranked the returns better after the news adjustment.",
          cell: ({ news_helped: helped }) => names(helped),
          className: "min-w-40",
        },
        {
          name: "News did not help",
          hint: "The strategies whose rating did not rank them better after it.",
          cell: ({ news_did_not_help: others }) => names(others),
          className: "min-w-40",
        },
      ]}
      fewCases={fewCasesOf(texts.too_few_cases)}
    />
  )
}

const HEADINGS = [
  "Scan date",
  "Stock",
  "Outlook",
  "Return",
  "Reason for the outlook",
  "News",
  "Reason for the news points",
]
const CELL = "border-b px-2 py-1 text-left align-baseline"

function Misses({
  label,
  misses,
}: {
  label: string
  misses: LearningSummary["largest_misses"]
}) {
  return (
    <div className="max-w-full overflow-x-auto border-y">
      <table aria-label={label} className="border-separate border-spacing-0">
        <thead>
          <tr>
            {HEADINGS.map((heading) => (
              <th
                key={heading}
                scope="col"
                className={cn(CELL, "font-medium whitespace-nowrap")}
              >
                {heading}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="[&>tr:last-child>*]:border-b-0">
          {misses.map((miss) => (
            <tr key={`${miss.scan_date} ${miss.ticker} ${miss.sentence}`}>
              <td className={cn(CELL, "whitespace-nowrap tabular-nums")}>
                <time dateTime={miss.scan_date}>
                  {formatSessionDate(miss.scan_date)}
                </time>
              </td>
              <td className={cn(CELL, "font-medium")}>{miss.ticker}</td>
              <td className={cn(CELL, "min-w-52 tabular-nums")}>
                {miss.sentence}
              </td>
              <td className={cn(CELL, "text-right tabular-nums")}>
                {formatMeanReturn(miss.return_percent)}
              </td>
              <td className={cn(CELL, "min-w-52")}>{miss.outlook_reason}</td>
              <td className={cn(CELL, "text-right tabular-nums")}>
                {formatAdjustment(miss.news_adjustment)}
              </td>
              <td className={cn(CELL, "min-w-52")}>{miss.news_reason}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
