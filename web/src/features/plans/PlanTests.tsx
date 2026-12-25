import type { ReactNode } from "react"

import { isNotFound } from "@/api/client"
import { usePlanTests } from "@/api/queries"
import type {
  Meta,
  PlanFigures,
  PlanTest,
  ReturnFigures,
  Strategy,
  TradeFigures,
} from "@/api/types"
import { LoadState } from "@/components/LoadState"
import { Message } from "@/components/Message"
import { Notes } from "@/components/Notes"
import { PageSection } from "@/components/PageSection"
import {
  type Column,
  SideBySideTable,
} from "@/features/trackRecord/SideBySideTable"
import {
  DASH,
  formatCost,
  formatCount,
  formatPoints,
  formatRiskMultiple,
  formatSessionDate,
  formatTimes,
} from "@/lib/format"

import { exitShares } from "./exitShares"
import {
  comparisonColumns,
  justHolding,
  returnColumns,
  WITH_THE_PLAN,
} from "./returnColumns"

const ANY_STOCK = "Any stock"

interface PlanTestsProps {
  strategy: Strategy | null
  meta: Meta
}

/** The whole test of the plan of a strategy on past prices, or why there is none. */
export function PlanTests({ strategy, meta }: PlanTestsProps) {
  const { data, error } = usePlanTests()
  if (data) {
    const test = data.tests.find((entry) => entry.strategy === strategy)
    if (!test) return <Message title="No test of this plan" />
    return <Test test={test} meta={meta} />
  }
  if (isNotFound(error)) {
    return (
      <Message title="No test of the plans to show">
        <p>{error?.message}</p>
      </Message>
    )
  }
  return (
    <LoadState
      error={error}
      loadingTitle="Loading the test of the plans"
      failedTitle="The test of the plans could not be loaded"
    />
  )
}

function Test({ test, meta }: { test: PlanTest; meta: Meta }) {
  const { chosen, any_stock: anyStock } = test.overall
  const holding = justHolding(test.holding_sessions)
  const mark = { name: "too few trades", description: test.too_few }
  const returns = (label: string, rows: [string, ReturnFigures][]) => (
    <SideBySideTable
      label={label}
      rowHeading=""
      rows={rows.map(([name]) => name)}
      sides={[{ name: null, values: rows.map(([, figures]) => figures) }]}
      columns={returnColumns(test.tail_share)}
      fewCases={{ isFew, mark }}
    />
  )
  return (
    <div className="flex flex-col gap-6">
      <PageSection
        text={{
          name: test.name,
          description:
            test.first_day === null || test.as_of === null
              ? undefined
              : `Tested from ${formatSessionDate(test.first_day)} to ${formatSessionDate(test.as_of)}, with a cost of ${formatCost(test.cost_per_side)} per purchase and per sale.`,
        }}
      >
        <p>{chosen.comparison.text}</p>
      </PageSection>

      <PageSection text={{ name: "Same purchases" }}>
        {returns("Same purchases", [
          [WITH_THE_PLAN, chosen.comparison.plan],
          [holding, chosen.comparison.holding],
        ])}
      </PageSection>

      <PageSection
        text={{
          name: "The same rules in any stock",
          description:
            "Bought whether or not the strategy fitted, so this shows what the choice of the stocks adds.",
        }}
      >
        <p>{anyStock.comparison.text}</p>
        {returns("The same rules in any stock", [
          [WITH_THE_PLAN, anyStock.comparison.plan],
          [holding, anyStock.comparison.holding],
        ])}
      </PageSection>

      <PageSection
        text={{ name: "By year of the purchase" }}
        about="same purchases"
      >
        <SideBySideTable
          label="By year of the purchase"
          rowHeading="Bought in"
          rows={test.years.map(({ year }) => String(year))}
          sides={[
            {
              name: WITH_THE_PLAN,
              values: test.years.map((period) => period.chosen.comparison.plan),
            },
            {
              name: holding,
              values: test.years.map(
                (period) => period.chosen.comparison.holding
              ),
            },
          ]}
          columns={comparisonColumns(test.tail_share).slice(0, -1)}
          fewCases={{ isFew, mark }}
        />
      </PageSection>

      <PageSection text={{ name: "All trades with the plan" }}>
        {returns("All trades with the plan", [
          ["Ended", chosen.closed],
          ["Still open, at the last close", chosen.open],
          [`${ANY_STOCK}: ended`, anyStock.closed],
          [`${ANY_STOCK}: still open`, anyStock.open],
        ])}
        <Ended name="Ended" figures={chosen.closed} meta={meta} />
        <Ended
          name={`${ANY_STOCK}: ended`}
          figures={anyStock.closed}
          meta={meta}
        />
      </PageSection>

      <PageSection text={{ name: "What became of the signals" }}>
        <SideBySideTable
          label="What became of the signals"
          rowHeading=""
          rows={["The strategy fitted", ANY_STOCK]}
          sides={[{ name: null, values: [chosen, anyStock] }]}
          columns={SIGNAL_COLUMNS}
        />
      </PageSection>
      <Notes notes={test.notes} />
    </div>
  )
}

const isFew = ({ trades, enough_trades: isEnough }: ReturnFigures) =>
  trades > 0 && !isEnough

function Ended({
  name,
  figures,
  meta,
}: {
  name: string
  figures: TradeFigures
  meta: Meta
}): ReactNode {
  const { trades, mean_r: meanR, mean_sessions: mean } = figures
  if (trades === 0) return null
  return (
    <p>
      {name}: {exitShares(figures, meta)}. Held{" "}
      {mean === null ? DASH : formatTimes(mean)} sessions on average, median{" "}
      {figures.median_sessions === null
        ? DASH
        : formatPoints(figures.median_sessions)}
      .
      {meanR !== null && (
        <> Mean result {formatRiskMultiple(meanR)} times the risk.</>
      )}
    </p>
  )
}

const SIGNAL_COLUMNS: Column<PlanFigures>[] = [
  count("Signals", ({ counts }) => counts.signals),
  count("Trades", ({ counts }) => counts.trades),
  count(
    "Price ran away",
    ({ counts }) => counts.ran_away,
    "The stock opened above the buy limit, so it was not bought."
  ),
  count("No plan", ({ counts }) => counts.no_plan),
  count(
    "A trade was open",
    ({ counts }) => counts.ignored,
    "The stock was held already, so it was not bought again."
  ),
  count("Next session to come", ({ counts }) => counts.waiting),
  count("Stocks", ({ stocks }) => stocks, "With at least one trade."),
  count("Days", ({ entry_days: days }) => days, "On which a trade began."),
]

function count(
  name: string,
  value: (figures: PlanFigures) => number,
  hint?: string
): Column<PlanFigures> {
  return {
    name,
    hint,
    cell: (figures) => formatCount(value(figures)),
    className: "w-26 whitespace-nowrap",
  }
}
