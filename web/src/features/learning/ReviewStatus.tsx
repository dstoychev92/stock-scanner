import {
  type ReviewRequest,
  useLastReviewRequest,
  useReviewLearning,
} from "@/api/queries"
import type { Learning } from "@/api/types"
import { Button } from "@/components/ui/button"

/** What is in effect, when the next review is made, and the button that makes one now. */
export function ReviewStatus({ learning }: { learning: Learning }) {
  const review = useReviewLearning()
  const last = useLastReviewRequest()
  // One that was started before a reload or in another window is known to the server only.
  const isRunning = (last?.isPending ?? false) || learning.review_running
  return (
    <>
      <dl className="grid grid-cols-[max-content_minmax(0,1fr)] gap-x-4">
        <Fact name="Weights" value={learning.weights_text} />
        <Fact name="Lessons" value={learning.lessons_text} />
        <Fact name="Next review" value={learning.next_review_text} />
      </dl>
      <div className="flex min-h-7 flex-wrap items-center gap-x-3 gap-y-1">
        <Button
          size="sm"
          variant="outline"
          disabled={isRunning}
          onClick={() => {
            review.mutate()
          }}
        >
          Review now
        </Button>
        <div role="status" className="flex items-center gap-3">
          {isRunning ? (
            <>
              <progress
                aria-label="Review"
                className="h-1.5 w-24 accent-foreground"
              />
              {learning.review_running_text}
            </>
          ) : (
            last?.message
          )}
        </div>
        {!isRunning && last?.error && !isOutdated(last, learning) && (
          <p role="alert" className="border-l-4 border-destructive py-0.5 pl-3">
            {last.error.message}
          </p>
        )}
      </div>
    </>
  )
}

function Fact({ name, value }: { name: string; value: string }) {
  return (
    <>
      <dt className="text-muted-foreground">{name}</dt>
      <dd>{value}</dd>
    </>
  )
}

/** Whether a review was made after the refusal, so that its reason is no longer of interest. */
function isOutdated(
  { submittedAt }: ReviewRequest,
  { review }: Learning
): boolean {
  return review !== null && Date.parse(review.reviewed_at) > submittedAt
}
