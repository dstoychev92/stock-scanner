import type { Learning, LessonProposal, WeightProposal } from "@/api/types"
import { PageSection } from "@/components/PageSection"
import { formatLocalTime } from "@/lib/format"

import { EvidenceTable } from "./EvidenceTable"
import { LessonText } from "./LessonText"
import { proposalRow } from "./proposalRows"
import { Tag } from "./Tag"

/** What cannot be decided about: too few cases, samples, and what is decided. Never a button. */
export function OtherProposals({ learning }: { learning: Learning }) {
  const { texts, review } = learning
  const weights = learning.weight_proposals.filter((own) => !own.is_waiting)
  const lessons = learning.lesson_proposals.filter((own) => !own.is_waiting)
  if (weights.length + lessons.length === 0) return null
  return (
    <PageSection text={texts.other_proposals}>
      {weights.length > 0 && (
        <EvidenceTable
          label="Other proposed weights"
          nameHeading="Part"
          weightHeading="Weight"
          resultHeading="State"
          texts={texts}
          rows={weights.map((own) => proposalRow(own, <State of={own} />))}
        />
      )}
      {lessons.some((own) => own.is_sample) && <p>{review?.lessons_text}</p>}
      {lessons.length > 0 && (
        <ul
          aria-label="Other proposed lessons"
          className="w-full max-w-5xl divide-y border-y"
        >
          {lessons.map((own) => (
            <li key={own.id} className="flex flex-col gap-0.5 py-2">
              <LessonText
                lesson={own.content}
                tag={own.is_sample && <Tag mark={texts.sample} isSample />}
              />
              <State of={own} />
            </li>
          ))}
        </ul>
      )}
    </PageSection>
  )
}

/** Why it cannot be approved, or what became of it and when. */
function State({ of: own }: { of: WeightProposal | LessonProposal }) {
  return (
    <p>
      {own.not_actionable_text}
      {own.decision_text !== null && (
        <>
          Proposal {own.id}: {own.decision_text}
          {own.decided_at !== null && (
            <>
              ,{" "}
              <time dateTime={own.decided_at} className="tabular-nums">
                {formatLocalTime(own.decided_at)}
              </time>
            </>
          )}
        </>
      )}
    </p>
  )
}
