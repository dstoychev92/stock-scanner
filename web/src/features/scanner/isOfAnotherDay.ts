import type { ExplanationAnswer } from "@/api/types"

/** Whether a text is about later prices than the scan that it is shown beside. */
export function isOfAnotherDay(answer: ExplanationAnswer | undefined): boolean {
  return answer?.explanation != null && answer.as_of !== answer.scan_date
}
