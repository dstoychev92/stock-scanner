import type { ExcludedStock, Meta } from "@/api/types"

import { ChartSection } from "./chart/ChartSection"
import { CompanySection } from "./CompanySection"
import { DetailsLayout } from "./DetailsLayout"
import { HistorySection } from "./HistorySection"
import { NewsSection } from "./NewsSection"

interface ExcludedDetailsProps {
  stock: ExcludedStock
  meta: Meta
  onClose: () => void
  /** Whether it covers the table, so that closing leads back to it. */
  coversTable: boolean
}

/** What is known about a stock without a rating, and why it has none. */
export function ExcludedDetails({
  stock,
  meta,
  onClose,
  coversTable,
}: ExcludedDetailsProps) {
  const { ticker, name, sector, reasons } = stock
  return (
    <DetailsLayout
      ticker={ticker}
      name={name}
      summary={sector}
      onClose={onClose}
      coversTable={coversTable}
    >
      <CompanySection ticker={ticker} meta={meta} />
      <section
        aria-label="Why it is excluded"
        className="flex flex-col gap-1.5"
      >
        <h3 className="font-semibold">Why it is excluded</h3>
        <ul className="list-disc pl-4 font-medium">
          {meta.exclusion_reasons
            .filter(({ id }) => reasons.includes(id))
            .map(({ id, name: reason }) => (
              <li key={id}>{reason}</li>
            ))}
        </ul>
        <p className="text-muted-foreground">
          The scan gives an excluded stock no rating, so there is no base rate
          and no written assessment of it either.
        </p>
      </section>
      <ChartSection ticker={ticker} meta={meta} />
      <NewsSection ticker={ticker} meta={meta} explanation={null} />
      <HistorySection ticker={ticker} meta={meta} />
    </DetailsLayout>
  )
}
