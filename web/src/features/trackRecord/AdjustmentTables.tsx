import { useMeta } from "@/api/queries"
import type { TrackRecord } from "@/api/types"
import {
  formatCorrelation,
  formatCount,
  formatReturn,
  formatShare,
} from "@/lib/format"

import { fewCasesOf } from "./fewCases"
import { SideBySideTable } from "./SideBySideTable"

/** What followed the news adjustments, and whether they made the ratings better. */
export function AdjustmentTables({ record }: { record: TrackRecord }) {
  const { data: meta } = useMeta()
  const { groups, correlations, correlation_text: text } = record.adjustment
  const { name } = record.texts.adjustment
  const fewCases = fewCasesOf(record)
  return (
    <>
      <SideBySideTable
        label={name}
        rowHeading="Adjustment"
        rows={groups.map((group) => group.name)}
        sides={[{ name: null, values: groups }]}
        columns={[
          {
            name: "Cases",
            cell: ({ cases }) => formatCount(cases),
            className: "w-16",
          },
          {
            name: "Mean return",
            cell: ({ mean_return: mean }) => formatReturn(mean),
            className: "w-28",
          },
          {
            name: "Gains",
            cell: ({ gain_share: share }) => formatShare(share),
            className: "w-20",
          },
        ]}
        fewCases={fewCases}
      />
      <p className="text-muted-foreground">{text}</p>
      <SideBySideTable
        label={`${name}: rank correlations`}
        rowHeading="Rating"
        rows={correlations.map(
          ({ variant }) =>
            meta?.variants.find(({ id }) => id === variant)?.name ?? variant
        )}
        sides={[{ name: null, values: correlations }]}
        columns={[
          {
            name: "Cases",
            cell: ({ cases }) => formatCount(cases),
            className: "w-16",
          },
          {
            name: "Base",
            cell: ({ base }) => formatCorrelation(base),
            className: "w-28",
          },
          {
            name: "Final",
            cell: ({ final }) => formatCorrelation(final),
            className: "w-20",
          },
        ]}
        fewCases={fewCases}
      />
    </>
  )
}
