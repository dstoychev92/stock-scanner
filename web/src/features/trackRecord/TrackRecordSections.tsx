import type { TrackRecord } from "@/api/types"
import { Choice } from "@/components/Choice"
import { FiguresOrReason } from "@/components/FiguresOrReason"
import { Notes } from "@/components/Notes"
import { PageSection } from "@/components/PageSection"
import { useUrlView } from "@/lib/useUrlView"

import { AdjustmentTables } from "./AdjustmentTables"
import { COUNT_COLUMNS } from "./countColumns"
import { CalibrationTable, FiguresTable } from "./Forecasts"
import { LoggedOutlooksTable } from "./LoggedOutlooksTable"
import { SideBySideTable } from "./SideBySideTable"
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
      <PageSection text={texts.status}>
        <StatusTable record={record} />
        {record.late !== null && <p>{record.late}</p>}
      </PageSection>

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

      <PageSection
        text={texts.comparison}
        about={canChooseModel ? model?.name : undefined}
      >
        <FiguresOrReason missing={model?.comparisons[0]?.missing}>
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
        </FiguresOrReason>
      </PageSection>

      <PageSection
        text={texts.calibration}
        about={hasCalibration ? calibratedOver : undefined}
      >
        <FiguresOrReason missing={comparison?.missing}>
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
        </FiguresOrReason>
      </PageSection>

      <PageSection text={texts.base_rate_alone}>
        <FiguresOrReason missing={alone[0]?.missing}>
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
          <FiguresOrReason missing={aloneForHorizon?.missing}>
            <CalibrationTable
              label={`${texts.calibration.name}: ${texts.base_rate_alone.name}`}
              record={record}
              sides={[
                { name: null, values: aloneForHorizon?.figures.bands ?? [] },
              ]}
            />
          </FiguresOrReason>
        </FiguresOrReason>
      </PageSection>

      <PageSection
        text={texts.adjustment}
        about={
          record.adjustment.missing === null
            ? record.adjustment.horizon_name
            : undefined
        }
      >
        <FiguresOrReason missing={record.adjustment.missing}>
          <AdjustmentTables
            name={texts.adjustment.name}
            adjustment={record.adjustment}
            tooFewCases={texts.too_few_cases}
          />
        </FiguresOrReason>
      </PageSection>

      <PageSection text={texts.logged}>
        <LoggedOutlooksTable label={texts.logged.name} />
      </PageSection>

      <Notes notes={record.notes} />
    </div>
  )
}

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
      columns={COUNT_COLUMNS}
    />
  )
}
