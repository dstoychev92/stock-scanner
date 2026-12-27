import {
  Bell,
  BriefcaseBusiness,
  ChartSpline,
  GraduationCap,
  History,
  ListChecks,
  ScanSearch,
} from "lucide-react"

export const SCANNER = {
  path: "/scanner",
  name: "Scanner",
  icon: ScanSearch,
  description:
    "The stocks of the latest scan with their ratings by strategy, their signs and company quality. Open a stock for its chart, its plan and what is written about it.",
}
export const PORTFOLIO = {
  path: "/portfolio",
  name: "Portfolio",
  icon: BriefcaseBusiness,
  description:
    "What you bought and sold, as you recorded it here: positions, profit and loss, and the same money in the index. The app never places an order.",
}
export const ALERTS = {
  path: "/alerts",
  name: "Alerts",
  icon: Bell,
  description:
    "What changed for the stocks you hold, by fixed rules, each with a suggested action. Checked with every scan.",
}
export const BACKTEST = {
  path: "/backtest",
  name: "Backtest",
  icon: History,
  description:
    "What followed past signals, rating bands and plans on past prices, beside all rated stocks and the index.",
}
export const TRACK_RECORD = {
  path: "/track-record",
  name: "Track record",
  icon: ListChecks,
  description:
    "How good the logged outlooks were once their outcomes were known, beside the base rate.",
}
export const LEARNING = {
  path: "/learning",
  name: "Learning",
  icon: GraduationCap,
  description:
    "The review of the results, about once a month: proposed changes of weights and lessons for the AI model. Nothing takes effect without your approval.",
}
export const CHANCE = {
  path: "/chance",
  name: "Chance model",
  icon: ChartSpline,
  description:
    "A chance of gain that code fits to past prices. Kept as evidence, not as a rating: its check on later years failed.",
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
