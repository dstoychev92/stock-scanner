import type { OutlookCounts } from "@/api/types"
import { DASH, formatCount, formatSessionDate } from "@/lib/format"

import type { Column } from "./SideBySideTable"

/** How far the scoring of what was logged is. */
export const COUNT_COLUMNS: Column<OutlookCounts>[] = [
  {
    name: "Logged",
    cell: ({ logged }) => formatCount(logged),
    className: "w-20",
  },
  {
    name: "Scored",
    cell: ({ scored }) => formatCount(scored),
    className: "w-20",
  },
  {
    name: "Waiting",
    cell: ({ waiting }) => formatCount(waiting),
    className: "w-20",
  },
  {
    name: "No price",
    hint: "There is no price to score them, and there never will be.",
    cell: ({ unavailable }) => formatCount(unavailable),
    className: "w-22",
  },
  {
    name: "Next decided on",
    cell: ({ next_due: due }) =>
      due === null ? (
        DASH
      ) : (
        <time dateTime={due}>{formatSessionDate(due)}</time>
      ),
    className: "w-38",
  },
]
