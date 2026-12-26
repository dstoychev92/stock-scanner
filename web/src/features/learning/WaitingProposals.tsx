import type { LearningDecision } from "@/api/queries"
import type { Learning } from "@/api/types"
import { Button } from "@/components/ui/button"

import type { DecisionActions } from "./actions"
import type { Question } from "./ConfirmDialog"
import { EvidenceTable } from "./EvidenceTable"
import { LessonText } from "./LessonText"
import { proposalRow } from "./proposalRows"
import { Reason } from "./Reason"

/** The proposals that the API says the user can decide about, and no others. */
export function WaitingProposals({
  learning,
  ...actions
}: { learning: Learning } & DecisionActions) {
  const { texts, nothing_waiting_text: nothing } = learning
  const weights = learning.weight_proposals.filter((own) => own.is_waiting)
  const lessons = learning.lesson_proposals.filter((own) => own.is_waiting)
  return (
    <>
      {nothing !== null && <Reason>{nothing}</Reason>}
      {weights.length > 0 && (
        <EvidenceTable
          label="Proposed weights that wait"
          nameHeading="Part"
          weightHeading="Weight"
          resultHeading="Proposal"
          texts={texts}
          rows={weights.map((own) =>
            proposalRow(
              own,
              <DecisionButtons
                id={own.id}
                about={`${own.name}, ${own.strategy_name}`}
                question={{
                  title: "Approve this change?",
                  text: own.approve_question,
                }}
                {...actions}
              />
            )
          )}
        />
      )}
      {lessons.length > 0 && (
        <ul
          aria-label="Proposed lessons that wait"
          className="w-full max-w-5xl divide-y border-y"
        >
          {lessons.map((own) => (
            <li
              key={own.id}
              className="flex items-start justify-between gap-6 py-2"
            >
              <LessonText lesson={own.content} />
              <DecisionButtons
                id={own.id}
                about={own.text}
                question={{
                  title: "Approve this lesson?",
                  about: own.text,
                  text: own.approve_question,
                }}
                {...actions}
              />
            </li>
          ))}
        </ul>
      )}
    </>
  )
}

interface DecisionButtonsProps extends DecisionActions {
  id: number
  /** Tells the buttons of several proposals apart. */
  about: string
  question: Omit<Question, "action" | "decision">
}

/** An approval changes something, so it asks first; a rejection does not. */
function DecisionButtons({
  id,
  about,
  question,
  isBusy,
  onAsk,
  onDecide,
}: DecisionButtonsProps) {
  const decision = (kind: LearningDecision["kind"]) => ({ kind, id })
  return (
    <span className="flex shrink-0 gap-2">
      <Button
        size="xs"
        variant="outline"
        aria-label={`Approve: ${about}`}
        disabled={isBusy}
        onClick={() => {
          onAsk({
            ...question,
            action: "Approve",
            decision: decision("approve"),
          })
        }}
      >
        Approve
      </Button>
      <Button
        size="xs"
        variant="outline"
        aria-label={`Reject: ${about}`}
        disabled={isBusy}
        onClick={() => {
          onDecide(decision("reject"))
        }}
      >
        Reject
      </Button>
    </span>
  )
}
