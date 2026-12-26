import type { Learning } from "@/api/types"
import { Button } from "@/components/ui/button"
import { formatLocalTime } from "@/lib/format"

import type { DecisionActions } from "./actions"
import { LessonText } from "./LessonText"
import { Reason } from "./Reason"
import { Tag } from "./Tag"

/** The approved lessons, marked where their pattern no longer holds. */
export function LessonsInUse({
  learning,
  isBusy,
  onAsk,
}: { learning: Learning } & DecisionActions) {
  const { lessons, texts, no_lessons_text: none } = learning
  if (none !== null) return <Reason>{none}</Reason>
  return (
    <ul
      aria-label={texts.lessons.name}
      className="w-full max-w-5xl divide-y border-y"
    >
      {lessons.map(({ id, content, ...own }) => (
        <li key={id} className="flex items-start justify-between gap-6 py-2">
          <div className="flex flex-col gap-0.5">
            <LessonText
              lesson={content}
              tag={own.needs_review && <Tag mark={texts.look_again} />}
            />
            {own.flag_text !== null && (
              <p className="tabular-nums">{own.flag_text}</p>
            )}
            <p className="text-xs text-muted-foreground">
              Approved on{" "}
              <time dateTime={own.approved_at} className="tabular-nums">
                {formatLocalTime(own.approved_at)}
              </time>
            </p>
          </div>
          <Button
            size="xs"
            variant="outline"
            aria-label={`Remove: ${content.lesson}`}
            disabled={isBusy}
            onClick={() => {
              onAsk({
                title: "Remove this lesson?",
                about: content.lesson,
                text: own.remove_question,
                action: "Remove",
                decision: { kind: "remove", id },
              })
            }}
          >
            Remove
          </Button>
        </li>
      ))}
    </ul>
  )
}
