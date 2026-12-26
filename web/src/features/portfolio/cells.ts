import { cn } from "@/lib/utils"

/** The cells of the tables of the portfolio. */
export const CELL = "border-b px-2 py-1 align-top max-[1400px]:px-1.5"
export const HEADING = cn(CELL, "align-bottom font-medium whitespace-nowrap")
export const NUMBER = "text-right tabular-nums"
/** The second, smaller line of a cell. */
export const SECOND_LINE = "block text-xs text-muted-foreground"
