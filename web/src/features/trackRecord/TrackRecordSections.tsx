import type { ReactNode } from "react"

import type { MissingFigures, OutlookCounts, TrackRecord } from "@/api/types"
import { Choice } from "@/components/Choice"
import { Notes } from "@/components/Notes"
import { DASH, formatCount, formatSessionDate } from "@/lib/format"
import { useUrlView } from "@/lib/useUrlView"

import { AdjustmentTables } from "./AdjustmentTables"
import { CalibrationTable, FiguresTable } from "./Forecasts"
import { LoggedOutlooksTable } from "./LoggedOutlooksTable"
import { type Column, SideBySideTable } from "./SideBySideTable"
import { viewFromUrl, viewToUrl } from "./view"

const ALL_HORIZONS = "all"

/** The track record page. A section without figures says what they wait for. */
export function TrackRecordSections({ record }: { record: TrackRecord }) {
  const [view, onChange] = useUrlView(
    (params) => viewFromUrl(params, record),
    (shown) => viewToUrl(shown, record)
  )
  const { texts, horizons, models, base_rate_alone: alone } = record
  const model = models.find(({ id }) => id === view.model) ?? models[0]
  const comparison = model?.comparisons.find(
    ({ horizon }) => horizon === view.horizon
  )
  const aloneForHorizon = alone.find(({ horizon }) => horizon === view.horizon)
  const calibratedOver = horizons.find(
    ({ horizon }) => horizon === view.horizon
  )?.name
  // All models together and one alone would be the same.
  const canChooseModel = models.length > 2
  const hasCalibration = alone.some(({ missing }) => missing === null)

  return (
    <div className="flex flex-col gap-6">
      <Section text={texts.status}>
        <StatusTable record={record} />
        {record.late !== null && <p>{record.late}</p>}
      </Section>

      {(canChooseModel || hasCalibration) && (
        <section
          aria-label="What to show"
          className="flex flex-wrap items-center gap-x-6 gap-y-2"
        >
          {canChooseModel && (
            <Choice
              label="AI model"
              options={models}
              value={view.model}
              onChange={(chosen) => {
                onChange({ model: chosen })
              }}
            />
          )}
          {hasCalibration && (
            <div className="flex items-center gap-1.5">
              <span className="text-muted-foreground">Calibration over</span>
              <Choice
                label="Calibration over"
                options={horizons.map(({ horizon, name }) => ({
                  id: String(horizon ?? ALL_HORIZONS),
                  name,
                }))}
                value={String(view.horizon ?? ALL_HORIZONS)}
                onChange={(id) => {
                  onChange({ horizon: id === ALL_HORIZONS ? null : Number(id) })
                }}
              />
            </div>
          )}
        </section>
      )}

      <Section
        text={texts.comparison}
        about={canChooseModel ? model?.name : undefined}
      >
        <Figures missing={model?.comparisons[0]?.missing}>
          <FiguresTable
            label={texts.comparison.name}
            record={record}
            sides={[
              {
                name: texts.model,
                values: model?.comparisons.map((entry) => entry.model) ?? [],
              },
              {
                name: texts.base_rate.name,
                hint: texts.base_rate.description,
                values:
                  model?.comparisons.map((entry) => entry.base_rate) ?? [],
              },
            ]}
          />
        </Figures>
      </Section>

      <Section
        text={texts.calibration}
        about={hasCalibration ? calibratedOver : undefined}
      >
        <Figures missing={comparison?.missing}>
          <CalibrationTable
            label={texts.calibration.name}
            record={record}
            sides={[
              { name: texts.model, values: comparison?.model.bands ?? [] },
              {
                name: texts.base_rate.name,
                hint: texts.base_rate.description,
                values: comparison?.base_rate.bands ?? [],
              },
            ]}
          />
        </Figures>
      </Section>

      <Section text={texts.base_rate_alone}>
        <Figures missing={alone[0]?.missing}>
          <FiguresTable
            label={texts.base_rate_alone.name}
            record={record}
            sides={[
              { name: null, values: alone.map((entry) => entry.figures) },
            ]}
          />
          <h3 className="font-medium">
            {texts.calibration.name}, {calibratedOver}
          </h3>
          <Figures missing={aloneForHorizon?.missing}>
            <CalibrationTable
              label={`${texts.calibration.name}: ${texts.base_rate_alone.name}`}
              record={record}
              sides={[
                { name: null, values: aloneForHorizon?.figures.bands ?? [] },
              ]}
            />
          </Figures>
        </Figures>
      </Section>

      <Section
        text={texts.adjustment}
        about={
          record.adjustment.missing === null
            ? record.adjustment.horizon_name
            : undefined
        }
      >
        <Figures missing={record.adjustment.missing}>
          <AdjustmentTables record={record} />
        </Figures>
      </Section>

      <Section text={texts.logged}>
        <LoggedOutlooksTable label={texts.logged.name} />
      </Section>

      <Notes notes={record.notes} />
    </div>
  )
}

function Section({
  text: { name, description },
  about,
  children,
}: {
  text: { name: string; description: string }
  /** Which of its figures are shown. */
  about?: string
  children: ReactNode
}) {
  return (
    <section aria-label={name} className="flex flex-col items-start gap-2">
      <div>
        <h2 className="text-sm font-semibold">
          {name}
          {about !== undefined && (
            <span className="font-normal text-muted-foreground">, {about}</span>
          )}
        </h2>
        <p className="text-muted-foreground">{description}</p>
      </div>
      {children}
    </section>
  )
}

/** Figures, or why there are none and when the first can come. */
function Figures({
  missing,
  children,
}: {
  missing: MissingFigures | null | undefined
  children: ReactNode
}) {
  if (!missing) return children
  return (
    <p className="border-l-4 py-0.5 pl-3">
      {missing.text}
      {missing.due !== null && (
        <>
          {" "}
          {missing.due_text}{" "}
          <time dateTime={missing.due} className="font-medium tabular-nums">
            {formatSessionDate(missing.due)}
          </time>
          .
        </>
      )}
    </p>
  )
}

const COUNTS: Column<OutlookCounts>[] = [
  {
    name: "Logged",
    cell: ({ logged }) => formatCount(logged),
    className: "w-20",
  },
  {
    name: "Scored",
    cell: ({ scored }) => formatCount(scored),
    className: "w-20",
  },
  {
    name: "Waiting",
    cell: ({ waiting }) => formatCount(waiting),
    className: "w-20",
  },
  {
    name: "No price",
    hint: "There is no price to score them, and there never will be.",
    cell: ({ unavailable }) => formatCount(unavailable),
    className: "w-22",
  },
  {
    name: "Next decided on",
    cell: ({ next_due: due }) =>
      due === null ? (
        DASH
      ) : (
        <time dateTime={due}>{formatSessionDate(due)}</time>
      ),
    className: "w-38",
  },
]

/** How many outlooks and base rates are logged, scored and waiting. */
function StatusTable({ record }: { record: TrackRecord }) {
  const { texts, horizons } = record
  return (
    <SideBySideTable
      label={texts.status.name}
      rowHeading="Horizon"
      rows={horizons.map(({ name }) => name)}
      sides={[
        { name: texts.outlook_counts, values: record.outlook_counts },
        { name: texts.base_rate_counts, values: record.base_rate_counts },
      ]}
      columns={COUNTS}
    />
  )
}
