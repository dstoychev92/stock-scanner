import type { ChanceModel, Meta } from "@/api/types"
import { PageSection } from "@/components/PageSection"
import { SideBySideTable } from "@/features/trackRecord/SideBySideTable"
import { DASH, formatLocalTime, formatReturn, formatShare } from "@/lib/format"

import { ChanceMark } from "./ChanceMark"
import { figureTexts } from "./checkFigures"

/** How the check came out at each fit, for every time span. */
export function FitsTable({
  fits,
  meta,
}: {
  fits: ChanceModel["fits"]
  meta: Meta
}) {
  const text = figureTexts(meta)
  return (
    <PageSection text={fits}>
      <SideBySideTable
        label={fits.name}
        rowHeading="Fitted"
        rows={fits.items.map(({ fitted_at: time }) => formatLocalTime(time))}
        sides={meta.chance.spans.map(({ id, name, description }) => ({
          name,
          hint: description,
          values: fits.items.map(
            ({ horizons }) => horizons.find(({ span }) => span === id) ?? null
          ),
        }))}
        columns={[
          {
            name: "Check",
            cell: (entry) =>
              entry ? (
                <ChanceMark confirmed={entry.confirmed} meta={meta} />
              ) : (
                DASH
              ),
            className: "w-32",
          },
          {
            ...text("skill"),
            cell: (entry) => formatReturn(entry?.skill ?? null),
            className: "w-18",
          },
          {
            ...text("within_day_auc"),
            cell: (entry) => formatShare(entry?.within_day_auc ?? null),
            className: "w-24",
          },
        ]}
      />
    </PageSection>
  )
}
