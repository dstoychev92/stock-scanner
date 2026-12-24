import { ArrowLeft, X } from "lucide-react"
import { useState } from "react"

import { useExplanation, useRunningCheck } from "@/api/queries"
import type { Meta, Scan, ScanRow } from "@/api/types"
import { DefinitionRows } from "@/components/DefinitionRows"
import { Button } from "@/components/ui/button"
import { useStartCheck } from "@/features/check/useStartCheck"
import { formatDetail, formatPrice, formatSessionDate } from "@/lib/format"

import { BuyRatings } from "./BuyRatings"
import { ChartSection } from "./chart/ChartSection"
import { CompanyQuality } from "./CompanyQuality"
import { EarningsSection } from "./EarningsSection"
import { ExplanationSection } from "./ExplanationSection"
import { HistorySection } from "./HistorySection"
import { NewsSection } from "./NewsSection"
import { RatingBreakdown } from "./RatingBreakdown"
import { type CasesView, SimilarCases } from "./SimilarCases"

interface StockDetailsProps {
  row: ScanRow
  scan: Scan
  meta: Meta
  onClose: () => void
  /** Whether it covers the table, so that closing leads back to it. */
  coversTable: boolean
}

/** Everything the scan knows about one rated stock. */
export function StockDetails({
  row,
  scan,
  meta,
  onClose,
  coversTable,
}: StockDetailsProps) {
  const [cases, setCases] = useState<CasesView>({
    horizon: null,
    likeToday: false,
  })
  const { data: answer, error } = useExplanation(row.ticker, scan.scan_date)
  const explanation = answer?.explanation ?? null
  const startCheck = useStartCheck()
  const isChecking = useRunningCheck() !== null
  return (
    <div className="flex h-full flex-col">
      <header className="flex items-start gap-3 border-b px-3 py-2">
        <div className="min-w-0 flex-1">
          <h2 className="flex items-baseline gap-2">
            <span className="text-base font-semibold">{row.ticker}</span>
            <span className="truncate" title={row.name}>
              {row.name}
            </span>
          </h2>
          <p className="text-muted-foreground">
            {row.sector} · Close{" "}
            <span className="font-medium text-foreground tabular-nums">
              {formatPrice(row.close)}
            </span>{" "}
            on{" "}
            <time dateTime={scan.scan_date}>
              {formatSessionDate(scan.scan_date)}
            </time>
          </p>
        </div>
        <Button
          size="sm"
          variant="outline"
          disabled={isChecking}
          onClick={() => {
            startCheck(row.ticker)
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
        key={row.ticker}
        className="relative flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto px-3 py-3"
      >
        <BuyRatings row={row} meta={meta} sessions={scan.change_sessions} />
        <ExplanationSection
          row={row}
          meta={meta}
          answer={answer}
          error={error}
        />
        <ChartSection ticker={row.ticker} meta={meta} />
        <RatingBreakdown row={row} meta={meta} />
        <CompanyQuality row={row} meta={meta} explanation={explanation} />
        <EarningsSection earnings={row.earnings} meta={meta} />
        <NewsSection
          ticker={row.ticker}
          meta={meta}
          explanation={explanation}
        />
        <SimilarCases
          row={row}
          scan={scan}
          meta={meta}
          explanation={explanation}
          view={cases}
          onChange={setCases}
        />
        <HistorySection ticker={row.ticker} meta={meta} />
        <section aria-label="Indicator values">
          <h3 className="font-semibold">Indicator values</h3>
          <DefinitionRows
            rows={meta.details.map(({ id, name, kind }) => ({
              id,
              name,
              value: formatDetail(row.details[id], kind),
            }))}
          />
          <p className="text-xs text-muted-foreground">
            Prices here are adjusted for splits and dividends.
          </p>
        </section>
      </div>
    </div>
  )
}
