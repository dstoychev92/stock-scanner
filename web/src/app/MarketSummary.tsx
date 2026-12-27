import type { Market } from "@/api/types"
import { useMeta, useScanStatus } from "@/api/queries"
import { DefinitionRows } from "@/components/DefinitionRows"
import { RatingChip } from "@/components/RatingChip"
import {
  Popover,
  PopoverContent,
  PopoverTitle,
  PopoverTrigger,
} from "@/components/ui/popover"
import { formatFigure, formatScore } from "@/lib/format"
import { cn } from "@/lib/utils"

import { HIDDEN_WITHOUT_ROOM } from "./headerRoom"

/** The market conditions: a chip that opens the figures behind it, and one line of text. */
export function MarketSummary({ market }: { market: Market }) {
  const meta = useMeta()
  const isRunning = useScanStatus().data?.state === "running"
  const hidden = HIDDEN_WITHOUT_ROOM[isRunning ? "running" : "idle"]
  return (
    // At least as wide as the chip: only the sentence is cut off, and left out where little of it
    // would be left. The chip opens the figures.
    <div className="flex min-w-22 flex-1 items-center gap-2">
      <Popover>
        <PopoverTrigger className="flex shrink-0 cursor-pointer items-center gap-1.5 rounded-sm">
          <span className="text-muted-foreground">Market</span>
          <RatingChip
            label="Market conditions"
            value={market.score}
            color={market.color}
          />
        </PopoverTrigger>
        <PopoverContent
          align="start"
          className="max-h-(--radix-popover-content-available-height) w-80 gap-3 overflow-y-auto text-[13px]"
        >
          <div>
            <PopoverTitle>Market conditions</PopoverTitle>
            <p className="text-muted-foreground">
              The average of these parts, each from 0 to 100. It never changes a
              stock&apos;s rating.
            </p>
          </div>
          <DefinitionRows
            rows={(meta.data?.market_components ?? []).map(({ id, name }) => ({
              id,
              name,
              value: formatScore(market.components[id] ?? null),
            }))}
          />
          <div>
            <h3 className="font-medium">Figures behind it</h3>
            <DefinitionRows
              rows={(meta.data?.market_figures ?? []).map(
                ({ id, name, kind }) => ({
                  id,
                  name,
                  value: formatFigure(market.figures[id], kind),
                })
              )}
            />
          </div>
        </PopoverContent>
      </Popover>
      <p
        className={cn(
          "truncate text-xs tracking-tight text-muted-foreground",
          hidden.sentence
        )}
        title={market.text}
      >
        {market.text}
      </p>
    </div>
  )
}
