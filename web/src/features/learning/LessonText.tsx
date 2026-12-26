import type { ReactNode } from "react"

import type { Lesson } from "@/api/types"

/** A lesson, the reason for it and the figures that it rests on. */
export function LessonText({
  lesson,
  tag,
}: {
  lesson: Lesson
  /** A mark after the lesson. */
  tag?: ReactNode
}) {
  return (
    <div className="flex max-w-4xl flex-col gap-0.5">
      <p>
        <span className="font-medium">{lesson.lesson}</span> {tag}
      </p>
      <p>{lesson.why}</p>
      <p className="text-muted-foreground tabular-nums">{lesson.basis}</p>
    </div>
  )
}
