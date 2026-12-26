/** What the page of the alerts shows, and its form in the URL. */

import type { AlertLevel, Meta } from "@/api/types"

export interface AlertsView {
  list: "current" | "log"
  /** Null for all levels. */
  level: AlertLevel | null
  /** Whether alerts that are marked as seen are shown too. */
  alsoSeen: boolean
  /** A ticker; null for all stocks. */
  stock: string | null
}

export function viewFromUrl(params: URLSearchParams, meta: Meta): AlertsView {
  const level = params.get("level")
  return {
    list: params.get("view") === "log" ? "log" : "current",
    level: meta.alert_levels.find(({ id }) => id === level)?.id ?? null,
    alsoSeen: params.get("seen") !== "no",
    stock: params.get("stock"),
  }
}

/** Only what differs from the defaults, so that the address stays short. */
export function viewToUrl(view: AlertsView): URLSearchParams {
  const params = new URLSearchParams()
  if (view.list === "log") params.set("view", "log")
  if (view.level !== null) params.set("level", view.level)
  if (!view.alsoSeen) params.set("seen", "no")
  if (view.stock !== null) params.set("stock", view.stock)
  return params
}
