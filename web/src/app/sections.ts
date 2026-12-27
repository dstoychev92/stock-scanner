import {
  Bell,
  BriefcaseBusiness,
  ChartSpline,
  GraduationCap,
  History,
  ListChecks,
  ScanSearch,
} from "lucide-react"

export const SCANNER = { path: "/scanner", name: "Scanner", icon: ScanSearch }
export const PORTFOLIO = {
  path: "/portfolio",
  name: "Portfolio",
  icon: BriefcaseBusiness,
}
export const ALERTS = { path: "/alerts", name: "Alerts", icon: Bell }
export const BACKTEST = { path: "/backtest", name: "Backtest", icon: History }
export const TRACK_RECORD = {
  path: "/track-record",
  name: "Track record",
  icon: ListChecks,
}
export const LEARNING = {
  path: "/learning",
  name: "Learning",
  icon: GraduationCap,
}
export const CHANCE = {
  path: "/chance",
  name: "Chance model",
  icon: ChartSpline,
}

/** The page about the check of one stock. It is reached from the search box in the header. */
export const CHECK = { path: "/check/:ticker" }

export function checkPath(ticker: string): string {
  return `/check/${encodeURIComponent(ticker)}`
}

/** The page about one position, by the id of its first purchase. */
export const POSITION = { path: "/portfolio/:id" }

export function positionPath(id: number): string {
  return `${PORTFOLIO.path}/${id}`
}

/** The page of the alerts, for one stock only. */
export function alertsPath(ticker: string): string {
  return `${ALERTS.path}?${new URLSearchParams({ stock: ticker }).toString()}`
}

/** The sections in the navigation, in its order. Only those that exist. */
export const SECTIONS = [
  SCANNER,
  PORTFOLIO,
  ALERTS,
  BACKTEST,
  TRACK_RECORD,
  LEARNING,
  CHANCE,
]
