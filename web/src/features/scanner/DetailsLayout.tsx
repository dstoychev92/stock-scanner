import { ArrowLeft, X } from "lucide-react"
import type { ReactNode } from "react"

import { useRunningCheck } from "@/api/queries"
import { Button } from "@/components/ui/button"
import { useStartCheck } from "@/features/check/useStartCheck"
import { HeldTag } from "@/features/portfolio/HeldTag"
import { BuyButton } from "@/features/portfolio/record/BuyButton"
import { SellButton } from "@/features/portfolio/record/SellButton"
import { useOpenPosition } from "@/features/portfolio/useOpenPosition"

import { CurrentRowContext } from "./currentRow"

interface DetailsLayoutProps {
  ticker: string
  name: string
  /** The line below the name. */
  summary: ReactNode
  onClose: () => void
  /** Whether it covers the table, so that closing leads back to it. */
  coversTable: boolean
  children: ReactNode
}

/** The details of any stock: a header that stays, and sections that scroll. */
export function DetailsLayout({
  ticker,
  name,
  summary,
  onClose,
  coversTable,
  children,
}: DetailsLayoutProps) {
  const startCheck = useStartCheck()
  const isChecking = useRunningCheck() !== null
  const position = useOpenPosition(ticker)
  return (
    <div className="flex h-full flex-col">
      <header className="flex items-start gap-3 border-b px-3 py-2">
        <div className="min-w-0 flex-1">
          <h2 className="flex items-baseline gap-2">
            <span className="text-base font-semibold">{ticker}</span>
            {/* In the panel everything is a tab stop, as in the current row of the table. */}
            <CurrentRowContext value>
              <HeldTag ticker={ticker} />
            </CurrentRowContext>
            <span className="truncate" title={name}>
              {name}
            </span>
          </h2>
          <p className="text-muted-foreground">{summary}</p>
        </div>
        <span className="flex gap-1">
          <BuyButton ticker={ticker} />
          {position && <SellButton position={position} />}
        </span>
        <Button
          size="sm"
          variant="outline"
          disabled={isChecking}
          onClick={() => {
            startCheck(ticker)
          }}
        >
          Check stock
        </Button>
        {coversTable ? (
          <Button size="sm" variant="outline" onClick={onClose}>
            <ArrowLeft aria-hidden />
            Back to the list
          </Button>
        ) : (
          <Button
            size="icon-sm"
            variant="ghost"
            aria-label="Close the details"
            onClick={onClose}
          >
            <X aria-hidden />
          </Button>
        )}
      </header>
      {/* The key puts another stock's details back at the top. Relative, so that the
          texts for screen readers inside do not make the page itself scroll. */}
      <div
        key={ticker}
        className="relative flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto px-3 py-3"
      >
        {children}
      </div>
    </div>
  )
}
