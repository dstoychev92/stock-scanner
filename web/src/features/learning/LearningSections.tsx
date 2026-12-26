import { useRef, useState } from "react"

import { type LearningDecision, useDecideLearning } from "@/api/queries"
import type { Learning } from "@/api/types"
import { Notes } from "@/components/Notes"
import { PageSection } from "@/components/PageSection"

import { ConfirmDialog, type Question } from "./ConfirmDialog"
import { DecisionNotice } from "./DecisionNotice"
import { LessonsInUse } from "./LessonsInUse"
import { NewestReview } from "./NewestReview"
import { OtherProposals } from "./OtherProposals"
import { OwnRecord } from "./OwnRecord"
import { ReviewStatus } from "./ReviewStatus"
import { WaitingProposals } from "./WaitingProposals"
import { WeightsInEffect } from "./WeightsInEffect"

/** The learning page. Only what waits for a decision has buttons to make one. */
export function LearningSections({ learning }: { learning: Learning }) {
  const { texts } = learning
  const [question, setQuestion] = useState<Question | null>(null)
  const notice = useRef<HTMLDivElement>(null)
  const decide = useDecideLearning()
  const send = (decision: LearningDecision) => {
    decide.mutate(decision, {
      // Whatever the answer is, it is read in the notice: the proposal may be gone by then.
      onSettled: () => {
        setQuestion(null)
        notice.current?.focus()
      },
    })
  }
  const actions = {
    isBusy: decide.isPending,
    onAsk: (next: Question) => {
      // The answer to the last decision goes, so that the next one is not mixed up with it.
      decide.reset()
      setQuestion(next)
    },
    onDecide: send,
  }

  return (
    <div className="flex flex-col gap-6">
      <PageSection text={texts.status}>
        <ReviewStatus learning={learning} />
      </PageSection>
      <PageSection text={texts.waiting}>
        <WaitingProposals learning={learning} {...actions} />
      </PageSection>
      <PageSection text={texts.review}>
        <NewestReview learning={learning} />
      </PageSection>
      <OtherProposals learning={learning} />
      <PageSection text={texts.weights}>
        <WeightsInEffect learning={learning} {...actions} />
      </PageSection>
      <PageSection text={texts.lessons}>
        <LessonsInUse learning={learning} {...actions} />
      </PageSection>
      <PageSection text={texts.own_record}>
        <OwnRecord learning={learning} />
      </PageSection>
      <Notes notes={learning.notes} />
      <DecisionNotice
        ref={notice}
        message={decide.data?.message ?? null}
        error={decide.error}
        onDismiss={decide.reset}
      />
      {question && (
        <ConfirmDialog
          question={question}
          isBusy={decide.isPending}
          onConfirm={() => {
            send(question.decision)
          }}
          onCancel={() => {
            setQuestion(null)
          }}
          onCloseAutoFocus={(event) => {
            // After an answer the button that opened it may be gone.
            if (notice.current?.hasChildNodes()) {
              event.preventDefault()
              notice.current.focus()
            }
          }}
        />
      )}
    </div>
  )
}
