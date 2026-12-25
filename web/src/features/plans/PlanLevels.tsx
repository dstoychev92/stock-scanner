import type { StockPlan } from "@/api/types"
import {
  formatCount,
  formatMove,
  formatPrice,
  formatTimes,
  formatSessionDate,
  formatShare,
} from "@/lib/format"

/** The prices of a plan with the rules behind them, or why there is no plan. */
export function PlanLevels({ plan }: { plan: StockPlan }) {
  const {
    levels,
    max_sessions: sessions,
    time_limit_rule: timeLimitRule,
    risk,
    reward,
    reward_to_risk: rewardToRisk,
  } = plan
  return (
    <>
      <p>
        Made after the close of{" "}
        <time dateTime={plan.day}>{formatSessionDate(plan.day)}</time>,{" "}
        <span className="font-medium tabular-nums">
          {formatPrice(plan.reference_price)}
        </span>
        , for the next session.
      </p>
      {plan.no_plan_text !== null ? (
        <p className="border-l-4 py-0.5 pl-3">{plan.no_plan_text}</p>
      ) : (
        <table aria-label={plan.name} className="w-full border-y">
          <thead className="sr-only">
            <tr>
              <th scope="col">Level</th>
              <th scope="col">Price</th>
              <th scope="col">From the last close</th>
            </tr>
          </thead>
          {levels.map(({ id, name, price, change, rule }) => (
            <Level
              key={id}
              name={name}
              value={formatPrice(price)}
              change={formatMove(change)}
              rule={rule}
            />
          ))}
          {sessions !== null && timeLimitRule !== null && (
            <Level
              name="Time limit"
              value={`${formatCount(sessions)} sessions`}
              rule={timeLimitRule}
            />
          )}
        </table>
      )}
      {risk !== null && (
        <p>
          Risk <Figure>{formatShare(risk)}</Figure>
          {reward !== null && rewardToRisk !== null && (
            <>
              , reward <Figure>{formatShare(reward)}</Figure>,{" "}
              {formatTimes(rewardToRisk)} times the risk
            </>
          )}
          , from the last close.
        </p>
      )}
    </>
  )
}

function Figure({ children }: { children: string }) {
  return <span className="font-medium tabular-nums">{children}</span>
}

function Level({
  name,
  value,
  change,
  rule,
}: {
  name: string
  value: string
  change?: string
  rule: string
}) {
  return (
    <tbody className="border-t first-of-type:border-t-0">
      <tr>
        <th scope="row" className="pt-1.5 text-left font-medium">
          {name}
        </th>
        <td className="w-28 pt-1.5 text-right font-medium tabular-nums">
          {value}
        </td>
        <td className="w-20 pt-1.5 text-right text-muted-foreground tabular-nums">
          {change}
        </td>
      </tr>
      <tr>
        <td colSpan={3} className="pb-1.5 text-xs text-muted-foreground">
          {rule}
        </td>
      </tr>
    </tbody>
  )
}
