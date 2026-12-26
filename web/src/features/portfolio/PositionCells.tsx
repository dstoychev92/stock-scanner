/** What the tables of positions and the head of one position show. */

import { Link } from "react-router"

import type { Meta, Position, PurchaseSnapshot, ShownRating } from "@/api/types"
import { positionPath } from "@/app/sections"
import { Hint } from "@/components/Hint"
import { RatingChip } from "@/components/RatingChip"
import { AlertMark } from "@/features/alerts/AlertMark"
import { RatingCheckMark } from "@/features/backtest/RatingCheckMark"
import {
  DASH,
  formatAllShares,
  formatCount,
  formatPrice,
  formatReturn,
  formatShares,
} from "@/lib/format"
import { cn } from "@/lib/utils"

import { SECOND_LINE } from "./cells"
import { DateText } from "./DateText"
import { Gain } from "./Gain"
import { planState } from "./planState"

export interface CellProps {
  position: Position
  meta: Meta
}

function None({ title }: { title?: string | undefined }) {
  return (
    <span className="text-muted-foreground" title={title}>
      {DASH}
    </span>
  )
}

/** The name is the ticker as long as no other is known. */
export function StockCell({
  position: { id, ticker, name, alerts },
}: CellProps) {
  return (
    <>
      <Link
        to={positionPath(id)}
        className="font-semibold underline-offset-2 hover:underline"
      >
        {ticker}
      </Link>
      {name !== ticker && (
        <span className={cn(SECOND_LINE, "truncate")} title={name}>
          {name}
        </span>
      )}
      <AlertMark ticker={ticker} alerts={alerts} />
    </>
  )
}

export function SharesCell({ position: { shares, purchases } }: CellProps) {
  return (
    <span title={formatAllShares(shares)}>
      {formatShares(shares)}
      {purchases.length > 1 && (
        <span className={SECOND_LINE}>
          {formatCount(purchases.length)} purchases
        </span>
      )}
    </span>
  )
}

export function CostCell({ position }: CellProps) {
  return (
    <>
      {formatPrice(position.cost_basis)}
      <span className={SECOND_LINE}>{formatPrice(position.average_cost)}</span>
    </>
  )
}

export function PriceCell({ position: { valuation, notices } }: CellProps) {
  if (!valuation) return <None title={notices.join(" ")} />
  return (
    <>
      {formatPrice(valuation.price)}
      <span className={SECOND_LINE}>
        <DateText date={valuation.price_date} />
      </span>
    </>
  )
}

export function ValueCell({ position: { valuation } }: CellProps) {
  return formatPrice(valuation?.value ?? null)
}

export function UnrealisedCell({ position: { valuation } }: CellProps) {
  return (
    <Gain
      value={valuation?.unrealised ?? null}
      fraction={valuation?.unrealised_return}
    />
  )
}

/** A dash before the first sale: nothing is realised yet. */
export function RealisedCell({
  position: { realised, realised_return: fraction },
}: CellProps) {
  return (
    <Gain value={fraction === null ? null : realised} fraction={fraction} />
  )
}

export function DaysCell({ position }: CellProps) {
  return formatCount(position.days_held)
}

export function BoughtCell({ position }: CellProps) {
  return <DateText date={position.opened_on} />
}

export function SoldCell({ position: { closed_on: date } }: CellProps) {
  return date === null ? <None /> : <DateText date={date} />
}

export function TotalCostCell({ position }: CellProps) {
  return formatPrice(position.total_cost)
}

export function ProceedsCell({ position }: CellProps) {
  return formatPrice(position.total_proceeds)
}

/** The return of the index over the same time, and how much better the stock did in money. */
export function IndexCell({
  position: {
    index: { plain_return: fraction, difference, problem },
  },
}: CellProps) {
  if (fraction === null && difference === null) {
    return <None title={problem ?? undefined} />
  }
  return (
    <>
      {formatReturn(fraction)}
      <span className="block text-xs">
        <Gain value={difference} />
      </span>
    </>
  )
}

/**
 * The rating at the newest purchase and now: of the strategy that it was made for, else of the one
 * that fitted best then, else of the one that fits best now.
 */
export function RatingCell({ position, meta }: CellProps) {
  const snapshot = position.purchases.at(-1)?.snapshot
  const now = position.ratings_now
  const id = snapshot?.strategy ?? snapshot?.best_strategy ?? now?.best_strategy
  const strategy = meta.strategies.find((entry) => entry.id === id)
  if (!snapshot || !strategy) {
    return <None title={meta.best_strategy.none} />
  }
  const { name } = strategy
  return (
    <span className="flex flex-col gap-0.5">
      <span className="flex items-center gap-1.5 whitespace-nowrap">
        {name}
        <RatingCheckMark strategy={strategy.id} isShort />
      </span>
      <span className="flex items-center gap-1">
        <Chip
          label={`${name} at the purchase`}
          rating={ratingOf(snapshot.ratings, strategy.id)}
        />
        <span aria-hidden className="text-muted-foreground">
          →
        </span>
        <Chip
          label={`${name} now`}
          rating={ratingOf(now?.ratings ?? [], strategy.id)}
        />
        {snapshot.date_note !== null && <DateNote snapshot={snapshot} />}
      </span>
    </span>
  )
}

/** That the ratings of a purchase are of a later day. */
function DateNote({ snapshot }: { snapshot: PurchaseSnapshot }) {
  return (
    <Hint
      text={snapshot.date_note}
      className="text-xs whitespace-nowrap text-muted-foreground"
    >
      later
    </Hint>
  )
}

function ratingOf(
  ratings: ShownRating[],
  strategy: ShownRating["strategy"]
): ShownRating | undefined {
  return ratings.find((entry) => entry.strategy === strategy)
}

function Chip({
  label,
  rating,
}: {
  label: string
  rating: ShownRating | undefined
}) {
  return (
    <RatingChip
      label={label}
      value={rating?.final ?? null}
      color={rating?.color ?? null}
    />
  )
}

/** The invalidation level stored at the newest purchase, and whether it held. */
export function InvalidationCell({ position, meta }: CellProps) {
  const level = position.purchases.at(-1)?.invalidation
  if (!level) return <None title={meta.invalidation.none} />
  return (
    <span title={level.sentence}>
      <span className="tabular-nums">{formatPrice(level.price)}</span>
      <span className="block text-xs">
        {level.closed_below_on !== null ? (
          <>
            closed below on <DateText date={level.closed_below_on} />
          </>
        ) : (
          <span className="text-muted-foreground">
            {level.closes === 0
              ? "no later close yet"
              : "not closed below since"}
          </span>
        )}
      </span>
    </span>
  )
}

/** Where the plan of the newest purchase stands. */
export function PlanCell({ position }: CellProps) {
  const plan = position.purchases.at(-1)?.plan
  if (!plan) return <None title="No strategy was named at the purchase." />
  return (
    <span title={plan.sentences.join("\n")}>
      {plan.name}
      <span className="block text-xs">{planState(plan)}</span>
    </span>
  )
}
