import type { CalibrationBand, ForecastFigures, TrackRecord } from "@/api/types"
import { formatBrierScore, formatCount, formatShare } from "@/lib/format"

import { CalibrationBar } from "./CalibrationBar"
import { fewCasesOf } from "./fewCases"
import { type Side, SideBySideTable } from "./SideBySideTable"

interface ForecastsProps {
  label: string
  record: TrackRecord
  sides: Side<ForecastFigures>[]
}

/** How good some forecasts were, one row per horizon. */
export function FiguresTable({ label, record, sides }: ForecastsProps) {
  const text = textsOf(record)
  return (
    <SideBySideTable
      label={label}
      rowHeading="Horizon"
      rows={record.horizons.map(({ name }) => name)}
      sides={sides}
      columns={[
        {
          ...text("cases"),
          cell: ({ cases }) => formatCount(cases),
          className: "w-16",
        },
        {
          ...text("true_share"),
          cell: ({ true_share: share }) => formatShare(share),
          className: "w-24",
        },
        {
          ...text("mean_probability"),
          cell: ({ mean_probability: mean }) => formatShare(mean),
          className: "w-28",
        },
        {
          ...text("brier_score"),
          cell: ({ brier_score: score }) => formatBrierScore(score),
          className: "w-26",
        },
      ]}
      fewCases={fewCasesOf(record.texts.too_few_cases)}
    />
  )
}

/** What share came true by stated probability. The values of a side are the bands. */
export function CalibrationTable({
  label,
  record,
  sides,
}: {
  label: string
  record: TrackRecord
  sides: Side<CalibrationBand>[]
}) {
  const text = textsOf(record)
  return (
    <SideBySideTable
      label={label}
      rowHeading="Stated"
      rows={sides[0]?.values.map(({ name }) => name) ?? []}
      sides={sides}
      columns={[
        {
          ...text("cases"),
          cell: ({ cases }) => formatCount(cases),
          className: "w-16",
        },
        {
          ...text("true_share"),
          cell: ({ true_share: share }) => formatShare(share),
          className: "w-24",
        },
        {
          name: "",
          cell: (band) => <CalibrationBar band={band} />,
          className: "w-54",
        },
      ]}
      fewCases={fewCasesOf(record.texts.too_few_cases)}
    />
  )
}

/** The name and the meaning of a figure. */
function textsOf({ figures }: TrackRecord) {
  return (id: string) => {
    const figure = figures.find((entry) => entry.id === id)
    return { name: figure?.name ?? id, hint: figure?.description }
  }
}
