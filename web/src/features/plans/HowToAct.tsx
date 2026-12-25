import { useEffect, useRef } from "react"
import { Link } from "react-router"

import type { Meta, StockPlan, StockPlans, Strategy } from "@/api/types"
import { Choice } from "@/components/Choice"
import { Notes } from "@/components/Notes"
import { RatingCheckMark } from "@/features/backtest/RatingCheckMark"
import { planTestLink } from "@/features/backtest/view"
import { formatRating } from "@/lib/format"

import { PlanLevels } from "./PlanLevels"
import { PlanTestSummary } from "./PlanTestSummary"

interface HowToActProps {
  /** The plans of the stock; undefined until they are loaded. */
  answer: StockPlans | undefined
  error: Error | null
  strategy: Strategy
  onStrategy: (strategy: Strategy) => void
  /** The rating from which on a strategy fits. */
  minRating: number
  /** Whether the chart shows the levels. */
  isDrawn: boolean
  onDrawn: (isDrawn: boolean) => void
  /** Whether the reader asked for this plan, so that it must be in view. */
  isAskedFor: boolean
  /** Changes each time the reader asks. */
  request: number
  meta: Meta
}

/** The plan of a strategy for a stock, and how the same rules did on past prices. */
export function HowToAct({
  answer,
  error,
  strategy,
  onStrategy,
  minRating,
  isDrawn,
  onDrawn,
  isAskedFor,
  request,
  meta,
}: HowToActProps) {
  const sectionRef = useRef<HTMLElement>(null)
  useEffect(() => {
    if (isAskedFor) sectionRef.current?.scrollIntoView({ block: "start" })
    // Not after a choice in the section itself, which is in view.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [request])

  const plan = answer?.plans.find((entry) => entry.strategy === strategy)
  return (
    <section
      ref={sectionRef}
      aria-label="How to act"
      className="flex scroll-mt-3 flex-col gap-2"
    >
      <h3 className="font-semibold">How to act</h3>
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1.5">
        <Choice
          label="Strategy of the plan"
          options={meta.strategies}
          value={strategy}
          onChange={onStrategy}
        />
        <label className="flex cursor-pointer items-center gap-1.5">
          <input
            type="checkbox"
            checked={isDrawn}
            onChange={(event) => {
              onDrawn(event.target.checked)
            }}
            className="size-3.5 accent-foreground"
          />
          Plan on the chart
        </label>
      </div>
      {plan && answer ? (
        <>
          {answer.old_prices !== null && (
            <p className="border-l-4 py-0.5 pl-3 font-medium">
              {answer.old_prices}
            </p>
          )}
          <Fit plan={plan} minRating={minRating} meta={meta} />
          <PlanLevels plan={plan} />
          <h4 className="pt-1 font-semibold">
            How these rules did on past prices
          </h4>
          {plan.test ? (
            <PlanTestSummary test={plan.test} name={plan.name} meta={meta} />
          ) : (
            <p>{answer.no_test}</p>
          )}
          <p>
            <Link
              to={planTestLink(strategy)}
              className="underline underline-offset-2"
            >
              Full test
            </Link>
          </p>
          <Notes notes={[...meta.plans.notes, ...(plan.test?.notes ?? [])]} />
        </>
      ) : error ? (
        <p role="alert">The plans could not be loaded. {error.message}</p>
      ) : (
        <p>Loading the plans…</p>
      )}
    </section>
  )
}

/** Whether the strategy of a plan fits the stock today. */
function Fit({
  plan,
  minRating,
  meta,
}: {
  plan: StockPlan
  minRating: number
  meta: Meta
}) {
  const { name, rating, fits, fits_text: words, strategy } = plan
  return (
    <div>
      <p className="flex flex-wrap items-center gap-x-2">
        <span>
          <span className="font-medium">{name}:</span>{" "}
          {rating !== null && fits !== null && (
            <>rating {formatRating(rating, minRating, fits)}, </>
          )}
          {words}.
        </span>
        {rating !== null && <RatingCheckMark strategy={strategy} />}
      </p>
      {!fits && plan.no_plan === null && <p>{meta.plans.not_fitting}</p>}
    </div>
  )
}
