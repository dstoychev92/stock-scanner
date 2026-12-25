import { useState } from "react"

import { useExplanation } from "@/api/queries"
import type { Meta, Scan, ScanRow } from "@/api/types"
import { DefinitionRows } from "@/components/DefinitionRows"
import { StockChanceSection } from "@/features/chance/StockChanceSection"
import { formatDetail, formatPrice, formatSessionDate } from "@/lib/format"

import { AssessmentSections } from "./AssessmentSections"
import { ChartSection } from "./chart/ChartSection"
import { CompanyQuality } from "./CompanyQuality"
import { CompanySection } from "./CompanySection"
import { DetailsLayout } from "./DetailsLayout"
import { EarningsSection } from "./EarningsSection"
import { ExplainedText } from "./ExplainedText"
import { Risks } from "./ExplanationParts"
import { HistorySection } from "./HistorySection"
import { isOfAnotherDay } from "./isOfAnotherDay"
import { NewsSection } from "./NewsSection"
import { RatingBreakdown } from "./RatingBreakdown"
import { type CasesView, SimilarCases } from "./SimilarCases"
import { StrategyRatings } from "./StrategyRatings"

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
  return (
    <DetailsLayout
      ticker={row.ticker}
      name={row.name}
      summary={
        <>
          {row.sector} · Close{" "}
          <span className="font-medium text-foreground tabular-nums">
            {formatPrice(row.close)}
          </span>{" "}
          on{" "}
          <time dateTime={scan.scan_date}>
            {formatSessionDate(scan.scan_date)}
          </time>
        </>
      }
      onClose={onClose}
      coversTable={coversTable}
    >
      <CompanySection ticker={row.ticker} meta={meta} />
      <AssessmentSections row={row} meta={meta} answer={answer} error={error} />
      <StrategyRatings
        row={row}
        scan={scan}
        meta={meta}
        // Otherwise it is among the reasons above.
        withInvalidation={isOfAnotherDay(answer)}
      />
      {explanation && (
        <ExplainedText explanation={explanation} meta={meta}>
          <Risks explanation={explanation} meta={meta} />
        </ExplainedText>
      )}
      <ChartSection ticker={row.ticker} meta={meta} />
      <RatingBreakdown row={row} meta={meta} />
      <CompanyQuality row={row} meta={meta} explanation={explanation} />
      <StockChanceSection
        ticker={row.ticker}
        scanDate={scan.scan_date}
        meta={meta}
      />
      <EarningsSection earnings={row.earnings} meta={meta} />
      <NewsSection ticker={row.ticker} meta={meta} explanation={explanation} />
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
    </DetailsLayout>
  )
}
