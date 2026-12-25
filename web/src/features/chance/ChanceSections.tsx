import type { ChanceModel, Meta } from "@/api/types"
import { Choice } from "@/components/Choice"
import { DefinitionRows } from "@/components/DefinitionRows"
import { Notes } from "@/components/Notes"
import { PageSection } from "@/components/PageSection"
import { formatLocalTime, formatSessionDate } from "@/lib/format"
import { useUrlView } from "@/lib/useUrlView"

import { BreakoutsTable } from "./BreakoutsTable"
import { CheckOnLaterYears, StatedChances } from "./CheckOnLaterYears"
import { FitsTable } from "./FitsTable"
import { LoggedChances } from "./LoggedChances"
import { viewFromUrl, viewToUrl } from "./view"

/** The page about the chance model: what it is, and what speaks for and against it. */
export function ChanceSections({
  model,
  meta,
}: {
  model: ChanceModel
  meta: Meta
}) {
  const [view, onChange] = useUrlView(
    (params) => viewFromUrl(params, model),
    (shown) => viewToUrl(shown, model)
  )
  const check = model.horizons.find(({ span }) => span === view.span)
  const about = check && `${check.name}, ${check.horizon} sessions`
  return (
    <div className="flex flex-col gap-6">
      <PageSection text={{ name: "The model", description: model.evidence }}>
        <Status model={model} />
      </PageSection>

      <section
        aria-label="What to show"
        className="flex flex-wrap items-center gap-x-1.5 gap-y-2"
      >
        <span className="text-muted-foreground">{meta.chance.span.name}</span>
        <Choice
          label={meta.chance.span.name}
          options={model.horizons.map(({ span, name }) => ({ id: span, name }))}
          value={view.span}
          onChange={(span) => {
            onChange({ span })
          }}
        />
      </section>

      {check && (
        <>
          <CheckOnLaterYears check={check} about={about} meta={meta} />
          <StatedChances check={check} about={about} />
        </>
      )}
      <BreakoutsTable
        breakouts={model.base_breakouts}
        horizon={check?.horizon}
        about={about}
        meta={meta}
      />
      <FitsTable fits={model.fits} meta={meta} />
      <LoggedChances scoring={model.scoring} span={view.span} meta={meta} />
      <Notes notes={model.notes} />
    </div>
  )
}

/** Which model it is, and when it is fitted again. */
function Status({ model }: { model: ChanceModel }) {
  const rows = [
    { id: "preset", name: "Stocks", value: model.preset },
    {
      id: "fitted",
      name: "Fitted",
      value: `${formatLocalTime(model.fitted_at)} (your time)`,
    },
    {
      id: "prices",
      name: "On prices from",
      value: `${formatSessionDate(model.first_date)} to ${formatSessionDate(model.fitted_to)}`,
    },
    {
      id: "confirmed",
      name: "Time spans confirmed",
      value:
        model.horizons
          .filter(({ confirmed }) => confirmed)
          .map(({ name }) => name)
          .join(", ") || "none",
    },
  ]
  return (
    <>
      <div className="w-full max-w-md border-y">
        <DefinitionRows rows={rows} />
      </div>
      <p>{model.next_fit}</p>
    </>
  )
}
