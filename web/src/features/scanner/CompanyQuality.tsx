import type {
  CompanyFigure,
  Explanation,
  FigureScore,
  Meta,
  Quality,
  ScanRow,
} from "@/api/types"
import { Hint } from "@/components/Hint"
import { RatingChip } from "@/components/RatingChip"
import { ScoreBar } from "@/components/ScoreBar"
import {
  formatCompanyFigure,
  formatCount,
  formatDate,
  formatLocalTime,
  formatScore,
} from "@/lib/format"

import { ExplainedText } from "./ExplainedText"

interface CompanyQualityProps {
  row: ScanRow
  meta: Meta
  explanation: Explanation | null
}

/** The quality rating of a company with all figures behind it. */
export function CompanyQuality({
  row,
  meta,
  explanation,
}: CompanyQualityProps) {
  const { quality } = row
  return (
    <section aria-label="Company quality" className="flex flex-col gap-2">
      <div className="flex items-center gap-2">
        <h3 className="font-semibold">Company quality</h3>
        {quality?.rating != null && (
          <>
            <RatingChip
              label={meta.quality.name}
              value={quality.rating}
              color={quality.color}
            />
            <span className="text-muted-foreground">
              {quality.available} of {quality.total} figures available
            </span>
          </>
        )}
      </div>
      {explanation && (
        <ExplainedText explanation={explanation} meta={meta}>
          <p>{explanation.company_quality}</p>
        </ExplainedText>
      )}
      {row.timing_only_reason !== null && (
        <p>No quality rating. {row.timing_only_reason}</p>
      )}
      {quality && <Figures quality={quality} sector={row.sector} meta={meta} />}
    </section>
  )
}

interface FiguresProps {
  quality: Quality
  sector: string
  meta: Meta
}

function Figures({ quality, sector, meta }: FiguresProps) {
  const { quarter, fiscal_year: year } = quality
  return (
    <>
      <table
        aria-label="Company figures"
        className="w-full table-fixed border-y text-xs"
      >
        <thead>
          <tr className="border-b text-left [&>th]:py-1 [&>th]:font-medium">
            <th scope="col">Figure</th>
            <th scope="col" className="w-16 text-right">
              Value
            </th>
            <th scope="col" className="w-24 pl-4">
              Score
            </th>
            <th scope="col" className="w-45 pl-4">
              Ranked among
            </th>
          </tr>
        </thead>
        <tbody className="divide-y">
          {meta.company_figures.map((figure) => (
            <FigureRow
              key={figure.id}
              figure={figure}
              entry={quality.figures[figure.id]}
              sector={sector}
              meta={meta}
            />
          ))}
        </tbody>
      </table>
      <div className="flex flex-col gap-1 text-xs text-muted-foreground">
        <p>
          <SectorValuation quality={quality} sector={sector} />
        </p>
        <p>
          Downloaded {formatLocalTime(quality.fetched_at)}. Latest quarter in
          the figures: {quarter ? `ended ${formatDate(quarter)}` : "unknown"};
          latest fiscal year: {year ? `ended ${formatDate(year)}` : "unknown"}.
        </p>
        <p>{meta.quality.description}</p>
      </div>
    </>
  )
}

interface FigureRowProps {
  figure: CompanyFigure
  entry: FigureScore | undefined
  sector: string
  meta: Meta
}

function FigureRow({ figure, entry, sector, meta }: FigureRowProps) {
  const isRanked = entry != null && entry.score !== null
  const scope = meta.figure_scopes.find(({ id }) => id === entry?.scope)
  const group = entry?.scope === "sector" ? sector : scope?.name
  return (
    <tr>
      <th scope="row" className="py-1 text-left font-normal">
        <Hint text={figure.description}>{figure.name}</Hint>
      </th>
      <td className="py-1 text-right font-medium tabular-nums">
        {formatCompanyFigure(entry?.value ?? null, figure.unit, entry?.loss)}
      </td>
      {isRanked ? (
        <>
          <td className="py-1 pl-4">
            <span className="flex items-center gap-2">
              <ScoreBar score={entry.score} />
              <span className="w-6 text-right font-medium tabular-nums">
                {formatScore(entry.score)}
              </span>
            </span>
          </td>
          <td className="py-1 pl-4 text-muted-foreground">
            <span className="flex gap-1" title={group}>
              <span className="truncate">{group}</span>
              <span className="shrink-0 tabular-nums">
                ({formatCount(entry.group_size ?? 0)})
              </span>
            </span>
          </td>
        </>
      ) : (
        <td colSpan={2} className="py-1 pl-4 text-muted-foreground">
          not available
        </td>
      )}
    </tr>
  )
}

/** What companies of the sector cost for their earnings, and this one against them. */
function SectorValuation({
  quality,
  sector,
}: {
  quality: Quality
  sector: string
}) {
  const { sector_pe: median, pe_to_sector: ratio } = quality
  if (median === null) {
    return `Too few companies in ${sector} have a price to earnings for a median.`
  }
  const own =
    ratio === null
      ? "This company has none to compare."
      : `This company is at ${formatCompanyFigure(ratio, "multiple")} times that.`
  return `Median price to earnings in ${sector}: ${formatCompanyFigure(median, "multiple")}. ${own}`
}
