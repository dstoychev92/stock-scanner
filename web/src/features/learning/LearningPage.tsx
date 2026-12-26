import { useLearning } from "@/api/queries"
import { LoadState } from "@/components/LoadState"

import { LearningSections } from "./LearningSections"

/** What the results suggest to change, and what the user approved of it. */
export function LearningPage() {
  const { data: learning, error } = useLearning()
  if (learning) return <LearningSections learning={learning} />
  return (
    <LoadState
      error={error}
      loadingTitle="Loading what was learned"
      failedTitle="What was learned could not be loaded"
    />
  )
}
