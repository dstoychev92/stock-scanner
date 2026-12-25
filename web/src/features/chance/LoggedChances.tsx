import type { ChanceModel, Meta, TimeSpan } from "@/api/types"
import { FiguresOrReason } from "@/components/FiguresOrReason"
import { Notes } from "@/components/Notes"
import { PageSection } from "@/components/PageSection"
import { CalibrationBar } from "@/features/trackRecord/CalibrationBar"
import { COUNT_COLUMNS } from "@/features/trackRecord/countColumns"
import { SideBySideTable } from "@/features/trackRecord/SideBySideTable"
import { formatBrierScore, formatCount, formatShare } from "@/lib/format"

interface LoggedChancesProps {
  scoring: ChanceModel["scoring"]
  span: TimeSpan
  meta: Meta
}

/** The chances that were logged day by day, and what became of them. */
export function LoggedChances({ scoring, span, meta }: LoggedChancesProps) {
  const { name, description, halves, horizons, missing, notes } = scoring
  const rows = horizons.map(
    (entry) => `${entry.name}, ${entry.horizon} sessions`
  )
  const shown = horizons.find((entry) => entry.span === span)
  const fewCases = {
    isFew: ({ cases, enough_cases: enough }: Judged) => cases > 0 && !enough,
    mark: {
      name: meta.chance.too_few_cases.name,
      description: scoring.too_few_cases,
    },
  }
  return (
    <PageSection text={{ name, description }}>
      <SideBySideTable
        label={`${name}: how many`}
        rowHeading={meta.chance.span.name}
        rows={rows}
        sides={[{ name: null, values: horizons.map(({ counts }) => counts) }]}
        columns={COUNT_COLUMNS}
      />
      <FiguresOrReason missing={missing}>
        <SideBySideTable
          label={name}
          rowHeading={meta.chance.span.name}
          rows={rows}
          sides={[
            {
              name: null,
              values: horizons.map((entry) => ({
                ...entry,
                cases: entry.chances.cases,
                enough_cases: entry.chances.enough_cases,
              })),
            },
          ]}
          columns={[
            {
              name: "Cases",
              cell: ({ cases }) => formatCount(cases),
              className: "w-16",
            },
            {
              name: "Gains",
              cell: ({ chances }) => formatShare(chances.true_share),
              className: "w-20",
            },
            {
              name: "Mean stated",
              cell: ({ chances }) => formatShare(chances.mean_probability),
              className: "w-28",
            },
            {
              name: "Error, chances",
              cell: ({ chances }) => formatBrierScore(chances.brier_score),
              className: "w-32",
            },
            {
              name: "Error, normal chance",
              cell: ({ normal }) => formatBrierScore(normal.brier_score),
              className: "w-40",
            },
            {
              name: "Gains, higher chances",
              hint: halves,
              cell: ({ upper }) => formatShare(upper.gain_share),
              className: "w-42",
            },
            {
              name: "Gains, lower chances",
              hint: halves,
              cell: ({ lower }) => formatShare(lower.gain_share),
              className: "w-42",
            },
          ]}
          fewCases={fewCases}
        />
        {shown && (
          <>
            <h3 className="font-medium">
              Stated chance against what happened, {shown.name}
            </h3>
            <FiguresOrReason missing={shown.missing}>
              <SideBySideTable
                label={`${name}: by stated chance`}
                rowHeading="Stated"
                rows={shown.chances.bands.map((band) => band.name)}
                sides={[{ name: null, values: shown.chances.bands }]}
                columns={[
                  {
                    name: "Cases",
                    cell: ({ cases }) => formatCount(cases),
                    className: "w-16",
                  },
                  {
                    name: "Closed higher",
                    cell: ({ true_share: share }) => formatShare(share),
                    className: "w-28",
                  },
                  {
                    name: "",
                    cell: (band) => <CalibrationBar band={band} />,
                    className: "w-54",
                  },
                ]}
                fewCases={fewCases}
              />
            </FiguresOrReason>
          </>
        )}
      </FiguresOrReason>
      <Notes notes={notes} />
    </PageSection>
  )
}

interface Judged {
  cases: number
  enough_cases: boolean
}
