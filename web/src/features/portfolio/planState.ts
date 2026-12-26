import type { PlanStatus } from "@/api/types"
import { formatCount, formatDate, formatPrice } from "@/lib/format"

/**
 * Where a plan stands in a few words: what ended it first by the rules of its test, else how far
 * it is. All of it is in the sentences of the API.
 */
export function planState(plan: PlanStatus): string {
  const {
    problem,
    ended_by: reason,
    ended_on: ended,
    max_sessions: limit,
    exit_level: exitLevel,
  } = plan
  if (problem !== null) return "no plan"
  if (reason !== null && ended !== null) {
    switch (reason) {
      case "stop":
        return `stop-loss reached on ${formatDate(ended)}`
      case "target":
        return `sell level reached on ${formatDate(ended)}`
      case "time_limit":
        return `time limit passed on ${formatDate(ended)}`
      case "moving_exit":
        return `closed below the exit level on ${formatDate(plan.closed_below_on ?? ended)}`
      case "open":
        break
    }
  }
  if (plan.session === 0) return "no price since the purchase yet"
  if (limit !== null) {
    return `session ${formatCount(plan.session)} of ${formatCount(limit)}`
  }
  return exitLevel === null
    ? `session ${formatCount(plan.session)}`
    : `exit level ${formatPrice(exitLevel)}`
}
