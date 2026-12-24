import { ArrowLeft, X } from "lucide-react"
import type { ReactNode } from "react"

import { useRunningCheck } from "@/api/queries"
import { Button } from "@/components/ui/button"
import { useStartCheck } from "@/features/check/useStartCheck"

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
  return (
    <div className="flex h-full flex-col">
      <header className="flex items-start gap-3 border-b px-3 py-2">
        <div className="min-w-0 flex-1">
          <h2 className="flex items-baseline gap-2">
            <span className="text-base font-semibold">{ticker}</span>
            <span className="truncate" title={name}>
              {name}
            </span>
          </h2>
          <p className="text-muted-foreground">{summary}</p>
        </div>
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
