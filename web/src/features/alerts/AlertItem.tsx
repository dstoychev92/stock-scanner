import { useId } from "react"

import { useMarkAlert } from "@/api/queries"
import type { Alert } from "@/api/types"
import { Button } from "@/components/ui/button"
import { DateText } from "@/features/portfolio/DateText"
import { cn } from "@/lib/utils"

import { LevelTag } from "./LevelTag"
import { UnseenDot } from "./UnseenDot"

/** One alert: what happened, what it suggests, when, and whether the user has seen it. */
export function AlertItem({ alert }: { alert: Alert }) {
  const sentenceId = useId()
  const mark = useMarkAlert()
  const isSeen = alert.seen_at !== null
  const action = isSeen ? "Mark as not seen" : "Mark as seen"
  return (
    <li
      aria-label={alert.trigger_name}
      className={cn(
        "grid grid-cols-[6rem_minmax(0,1fr)_minmax(0,22rem)_8.5rem] items-start gap-x-4 py-2 min-[1500px]:grid-cols-[6rem_minmax(0,1fr)_minmax(0,30rem)_8.5rem]",
        isSeen && "text-muted-foreground"
      )}
    >
      <span>
        <LevelTag level={alert.level} isQuiet={isSeen} />
      </span>
      <div className="flex flex-col gap-0.5">
        <h4
          className={cn(
            "flex items-center gap-1.5",
            !isSeen && "font-semibold"
          )}
        >
          {alert.trigger_name}
          {!isSeen && <UnseenDot />}
        </h4>
        <p id={sentenceId}>{alert.sentence}</p>
        <p className="text-xs text-muted-foreground">
          Happened on <DateText date={alert.happened_on} />, first logged with
          the scan of <DateText date={alert.first_logged_on} />
        </p>
      </div>
      <div className="border-l pl-3">
        <p className="text-xs text-muted-foreground">Suggested</p>
        <p>{alert.action.text}</p>
      </div>
      <Button
        size="xs"
        variant={isSeen ? "ghost" : "outline"}
        className="justify-self-end font-normal"
        aria-label={`${action}: ${alert.trigger_name}, ${alert.name}`}
        // Tells several new warning signs of a stock apart.
        aria-describedby={sentenceId}
        disabled={mark.isPending}
        onClick={() => {
          mark.mutate({ id: alert.id, seen: !isSeen })
        }}
      >
        {action}
      </Button>
      {alert.past !== null && (
        // Across the columns, so that it stays on one line.
        <p className="col-span-3 col-start-2 text-xs text-muted-foreground">
          {alert.past}
        </p>
      )}
      {mark.error && (
        <p
          role="alert"
          className="col-span-full mt-1 border-l-4 border-destructive py-0.5 pl-3 text-foreground"
        >
          The mark could not be changed. {mark.error.message}
        </p>
      )}
    </li>
  )
}
