import type { LearningDecision } from "@/api/queries"

import type { Question } from "./ConfirmDialog"

/** What the sections do with a decision of the user. */
export interface DecisionActions {
  /** Whether a decision is being stored. */
  isBusy: boolean
  /** Asks before something that changes what is in effect. */
  onAsk: (question: Question) => void
  onDecide: (decision: LearningDecision) => void
}
