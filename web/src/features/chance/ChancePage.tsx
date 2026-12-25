import { isNotFound } from "@/api/client"
import { useChanceModel, useMeta } from "@/api/queries"
import { LoadState } from "@/components/LoadState"
import { Message } from "@/components/Message"

import { ChanceSections } from "./ChanceSections"

/** The model of the chance of gain and how it did on later years, or why there is none. */
export function ChancePage() {
  const model = useChanceModel()
  const meta = useMeta()

  if (model.data && meta.data) {
    return <ChanceSections model={model.data} meta={meta.data} />
  }
  if (isNotFound(model.error)) {
    return (
      <Message title="No chance model to show">
        <p>{model.error?.message}</p>
        <p className="text-muted-foreground">
          The next scan run fits the model on the cached prices, checks it on
          later years and stores both.
        </p>
      </Message>
    )
  }
  return (
    <LoadState
      error={model.error ?? meta.error}
      loadingTitle="Loading the chance model"
      failedTitle="The chance model could not be loaded"
    />
  )
}
