import type { ChanceModel, Meta } from "@/api/types"
import { PageSection } from "@/components/PageSection"
import { SideBySideTable } from "@/features/trackRecord/SideBySideTable"
import { formatCount, formatReturn, formatShare } from "@/lib/format"

interface BreakoutsTableProps {
  breakouts: ChanceModel["base_breakouts"]
  /** In sessions. */
  horizon: number | undefined
  /** The name of the time span. */
  about: string | undefined
  meta: Meta
}

/** What followed breakouts from a long low base, beside all breakouts and all stocks. */
export function BreakoutsTable({
  breakouts,
  horizon,
  about,
  meta,
}: BreakoutsTableProps) {
  const { title, description, note } = breakouts
  const groups = breakouts.groups.filter((group) => group.horizon === horizon)
  // A group without a case in some year has no row for it.
  const years = [
    ...new Set(groups.flatMap((group) => group.years.map(({ year }) => year))),
  ].sort((one, other) => one - other)
  return (
    <PageSection text={{ name: title, description }} about={about}>
      <SideBySideTable
        label={title}
        rowHeading="Year"
        rows={[...years.map(String), "All years"]}
        sides={groups.map((group) => ({
          name: group.name,
          values: [
            ...years.map(
              (year) =>
                group.years.find((entry) => entry.year === year)?.returns ??
                null
            ),
            group.total,
          ],
        }))}
        columns={[
          {
            name: "Cases",
            cell: (returns) => formatCount(returns?.cases ?? 0),
            className: "w-20",
          },
          {
            name: "Gains",
            cell: (returns) => formatShare(returns?.gain_share ?? null),
            className: "w-18",
          },
          {
            name: "Mean return",
            cell: (returns) => formatPercentReturn(returns?.mean_return),
            className: "w-26",
          },
        ]}
        fewCases={{
          isFew: (returns) =>
            returns !== null && returns.cases > 0 && !returns.enough_cases,
          mark: meta.chance.too_few_cases,
        }}
      />
      <p className="text-xs text-muted-foreground">{note}</p>
    </PageSection>
  )
}

/** The API sends these returns in percent. */
function formatPercentReturn(percent: number | null | undefined): string {
  return formatReturn(percent == null ? null : percent / 100)
}
