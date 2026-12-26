import { lazy, Suspense } from "react"

import { useLearning } from "@/api/queries"
import { LoadState } from "@/components/LoadState"

// Loaded when the page is first opened: it would make the start of the app larger.
const LearningSections = lazy(async () => ({
  default: (await import("./LearningSections")).LearningSections,
}))

/** What the results suggest to change, and what the user approved of it. */
export function LearningPage() {
  const { data: learning, error } = useLearning()
  const waiting = (
    <LoadState
      error={error}
      loadingTitle="Loading what was learned"
      failedTitle="What was learned could not be loaded"
    />
  )
  if (!learning) return waiting
  return (
    <Suspense fallback={waiting}>
      <LearningSections learning={learning} />
    </Suspense>
  )
}
