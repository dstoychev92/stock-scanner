import type { ChanceCheck, Meta } from "@/api/types"
import { PageSection } from "@/components/PageSection"
import { CalibrationBar } from "@/features/trackRecord/CalibrationBar"
import { SideBySideTable } from "@/features/trackRecord/SideBySideTable"
import {
  formatChanceError,
  formatCount,
  formatReturn,
  formatShare,
} from "@/lib/format"

import { figureTexts } from "./checkFigures"

interface CheckProps {
  check: ChanceCheck
  /** The name of the time span. */
  about: string | undefined
}

/** The verdict about a time span with what it lacks, and the figures of each test year. */
export function CheckOnLaterYears({
  check,
  about,
  meta,
}: CheckProps & { meta: Meta }) {
  const { sentence, failed, pooled, years } = check
  const text = figureTexts(meta)
  const name = "The check on later years"
  return (
    <PageSection text={{ name }} about={about}>
      <p>{sentence}</p>
      {failed.length > 0 && (
        <div>
          <p>To be confirmed it needs, and does not have:</p>
          <ul className="list-disc pl-5">
            {failed.map((condition) => (
              <li key={condition}>{condition}</li>
            ))}
          </ul>
        </div>
      )}
      {pooled && (
        <SideBySideTable
          label={name}
          rowHeading="Test year"
          rows={[...years.map(({ year }) => String(year)), "All years"]}
          sides={[
            {
              name: null,
              values: [...years.map(({ judgement }) => judgement), pooled],
            },
          ]}
          columns={[
            {
              ...text("cases"),
              cell: ({ cases }) => formatCount(cases),
              className: "w-24",
            },
            {
              ...text("gain_share"),
              cell: ({ gain_share: share }) => formatShare(share),
              className: "w-20",
            },
            {
              ...text("brier"),
              cell: ({ brier }) => formatChanceError(brier),
              className: "w-32",
            },
            {
              ...text("reference_brier"),
              cell: ({ reference_brier: error }) => formatChanceError(error),
              className: "w-40",
            },
            {
              ...text("skill"),
              cell: ({ skill }) => formatReturn(skill),
              className: "w-20",
            },
            {
              ...text("within_day_auc"),
              cell: ({ within_day_auc: share }) => formatShare(share),
              className: "w-44",
            },
            {
              ...text("top_share"),
              cell: ({ top_share: share }) => formatShare(share),
              className: "w-36",
            },
            {
              ...text("bottom_share"),
              cell: ({ bottom_share: share }) => formatShare(share),
              className: "w-36",
            },
          ]}
        />
      )}
    </PageSection>
  )
}

/** Of the cases with a stated chance in each band, how many closed higher. */
export function StatedChances({ check, about }: CheckProps) {
  const { bands } = check
  if (bands.length === 0) return null
  const name = "Stated chance against what happened"
  return (
    <PageSection
      text={{
        name,
        description:
          "All test years together. If the chances were right, the share that closed higher would lie inside the band.",
      }}
      about={about}
    >
      <SideBySideTable
        label={name}
        rowHeading="Stated"
        rows={bands.map(({ lower, upper }) => `${lower} to under ${upper}%`)}
        sides={[{ name: null, values: bands }]}
        columns={[
          {
            name: "Cases",
            cell: ({ cases }) => formatCount(cases),
            className: "w-24",
          },
          {
            name: "Mean stated",
            cell: ({ mean_chance: chance }) => formatShare(chance),
            className: "w-28",
          },
          {
            name: "Closed higher",
            cell: ({ gain_share: share }) => formatShare(share),
            className: "w-28",
          },
          {
            name: "",
            cell: ({ lower, upper, gain_share: share }) => (
              <CalibrationBar band={{ lower, upper, true_share: share }} />
            ),
            className: "w-54",
          },
        ]}
      />
    </PageSection>
  )
}
