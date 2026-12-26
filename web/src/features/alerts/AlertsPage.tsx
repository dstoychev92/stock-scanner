import { useMeta } from "@/api/queries"
import type { Meta } from "@/api/types"
import { Choice } from "@/components/Choice"
import { LoadState } from "@/components/LoadState"
import { useUrlView } from "@/lib/useUrlView"

import { AlertLogSections } from "./AlertLogSections"
import { CurrentAlerts } from "./CurrentAlerts"
import { viewFromUrl, viewToUrl } from "./view"

/** What to look at about the held stocks, by fixed rules, and the log of all such alerts. */
export function AlertsPage() {
  const { data: meta, error } = useMeta()
  if (meta) return <Lists meta={meta} />
  return (
    <LoadState
      error={error}
      loadingTitle="Loading the alerts"
      failedTitle="The alerts could not be loaded"
    />
  )
}

function Lists({ meta }: { meta: Meta }) {
  const [view, onChange, onOpen] = useUrlView(
    (params) => viewFromUrl(params, meta),
    viewToUrl
  )
  const choice = (
    <Choice
      label="List"
      options={[
        { id: "current", name: "Current" },
        { id: "log", name: "Log" },
      ]}
      value={view.list}
      onChange={(list) => {
        onOpen({ list })
      }}
    />
  )
  return view.list === "log" ? (
    <AlertLogSections choice={choice} view={view} onChange={onChange} />
  ) : (
    <CurrentAlerts
      choice={choice}
      meta={meta}
      view={view}
      onChange={onChange}
    />
  )
}
