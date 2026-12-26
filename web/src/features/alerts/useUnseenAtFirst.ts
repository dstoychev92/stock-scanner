import { useState } from "react"

import type { Alert } from "@/api/types"

/**
 * The alerts that were not seen when this list was first shown. The order and the filter go by
 * them, so that an alert keeps its place when it is marked. They are taken anew when there are
 * other alerts, or when `choice` changes.
 */
export function useUnseenAtFirst(
  alerts: Alert[],
  choice: boolean
): ReadonlySet<Alert["id"]> {
  const key = [choice, ...alerts.map(({ id }) => id)].join(" ")
  const take = () => ({
    key,
    ids: new Set(
      alerts.filter(({ seen_at: at }) => at === null).map(({ id }) => id)
    ),
  })
  const [taken, setTaken] = useState(take)
  if (taken.key === key) return taken.ids
  const now = take()
  setTaken(now)
  return now.ids
}
