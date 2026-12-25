import type { Meta, PlanTestSummary as Test } from "@/api/types"
import {
  type Column,
  SideBySideTable,
} from "@/features/trackRecord/SideBySideTable"
import { formatCount, formatSessionDate } from "@/lib/format"
import { cn } from "@/lib/utils"

import { exitShares } from "./exitShares"
import {
  comparisonColumns,
  justHolding,
  type ReturnColumn,
  WITH_THE_PLAN,
} from "./returnColumns"

interface PlanTestSummaryProps {
  test: Test
  /** Of the plan. */
  name: string
  meta: Meta
}

/** What the rules of a plan would have done, against just holding the same purchases. */
export function PlanTestSummary({ test, name, meta }: PlanTestSummaryProps) {
  const {
    first_day: from,
    as_of: to,
    closed,
    comparison: { text, plan, holding },
  } = test
  const figures = comparisonColumns(test.tail_share)
  return (
    <>
      <p>{text}</p>
      <div className="max-w-full self-start">
        {" "}
        <SideBySideTable
          label={`Test of the ${name}`}
          rowHeading="Same purchases"
          rows={figures.map((figure) => figure.name)}
          sides={[{ name: null, values: figures }]}
          columns={[
            { name: WITH_THE_PLAN, side: plan, className: "w-28" },
            {
              name: justHolding(test.holding_sessions),
              side: holding,
              className: "w-50",
            },
          ].map(({ name: heading, side, className }): Column<ReturnColumn> => ({
            name: heading,
            cell: (figure) => (
              <span
                className={cn(!side.enough_trades && "text-muted-foreground")}
              >
                {figure.cell(side)}
              </span>
            ),
            className,
          }))}
        />
      </div>{" "}
      {closed.trades > 0 && (
        <p>
          Of the {formatCount(closed.trades)} trades that have ended:{" "}
          {exitShares(closed, meta)}.
          {!closed.enough_trades && (
            <span className="text-muted-foreground italic">
              {" "}
              {test.too_few}
            </span>
          )}
        </p>
      )}
      {from !== null && to !== null && (
        <p className="text-xs text-muted-foreground">
          Tested from {formatSessionDate(from)} to {formatSessionDate(to)}.
        </p>
      )}
    </>
  )
}
