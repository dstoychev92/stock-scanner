export const SCANNER = { path: "/scanner", name: "Scanner" }
export const BACKTEST = { path: "/backtest", name: "Backtest" }
export const TRACK_RECORD = { path: "/track-record", name: "Track record" }

export const CHANCE = { path: "/chance", name: "Chance model" }

/** The page about the check of one stock. It is reached from the search box in the header. */
export const CHECK = { path: "/check/:ticker" }

export function checkPath(ticker: string): string {
  return `/check/${encodeURIComponent(ticker)}`
}

/** The sections in the navigation. Only those that exist. */
export const SECTIONS = [SCANNER, BACKTEST, TRACK_RECORD, CHANCE]
