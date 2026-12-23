import { ArrowLeft, X } from "lucide-react"

import type { Meta, Scan, ScanRow } from "@/api/types"
import { DefinitionRows } from "@/components/DefinitionRows"
import { Hint } from "@/components/Hint"
import { Button } from "@/components/ui/button"
import { formatDetail, formatPrice, formatSessionDate } from "@/lib/format"

import { ChartSection } from "./chart/ChartSection"
import { RatingBreakdown } from "./RatingBreakdown"
import { RatingWithChange } from "./RatingWithChange"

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
        <section aria-label="Ratings" className="flex flex-col gap-1">
          <dl className="flex flex-wrap gap-x-8 gap-y-1">
            {meta.variants.map(({ id, name, description }) => (
              <div key={id} className="flex items-center gap-2">
                <dt>
                  <Hint text={description}>{name}</Hint>
                </dt>
                <dd>
                  <RatingWithChange
                    label={name}
                    rating={row.ratings[id]}
                    sessions={scan.change_sessions}
                  />
                </dd>
              </div>
            ))}
          </dl>
          <p className="text-xs text-muted-foreground">
            {meta.variants.some(({ id }) => row.ratings[id].timing_only) &&
              "Timing only, without company quality. "}
            Beside each rating: change over {scan.change_sessions} sessions.
          </p>
        </section>
        <ChartSection ticker={row.ticker} meta={meta} />
        <RatingBreakdown row={row} meta={meta} />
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
