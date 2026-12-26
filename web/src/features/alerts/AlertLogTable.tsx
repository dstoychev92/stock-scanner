import { Link } from "react-router"

import type { AlertAfter, LoggedAlert } from "@/api/types"
import { positionPath } from "@/app/sections"
import { DateText } from "@/features/portfolio/DateText"
import { formatDate, formatReturn, formatSessionCount } from "@/lib/format"
import { cn } from "@/lib/utils"

import { LevelTag } from "./LevelTag"

const CELL = "border-b px-2 py-1 text-left align-top"
const HEADINGS = [
  "Happened on",
  "Stock",
  "Level",
  "Alert",
  "First logged",
  "State",
]

interface AlertLogTableProps {
  label: string
  /** The newest first; not empty. */
  entries: LoggedAlert[]
}

/** The logged alerts and what the price did after each. It scrolls by itself. */
export function AlertLogTable({ label, entries }: AlertLogTableProps) {
  const headings = [
    ...HEADINGS,
    ...(entries[0]?.after ?? []).map(
      ({ sessions }) => `After ${formatSessionCount(sessions)}`
    ),
  ]
  return (
    <div className="relative max-h-160 max-w-full overflow-auto border-y">
      <table aria-label={label} className="border-separate border-spacing-0">
        <thead>
          <tr>
            {headings.map((heading, index) => (
              <th
                key={heading}
                scope="col"
                className={cn(
                  CELL,
                  "sticky top-0 z-10 bg-background font-medium whitespace-nowrap",
                  index >= HEADINGS.length && "text-right"
                )}
              >
                {heading}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {entries.map((entry) => (
            <Row key={entry.alert.id} entry={entry} />
          ))}
        </tbody>
      </table>
    </div>
  )
}

function Row({ entry: { alert, after } }: { entry: LoggedAlert }) {
  const { ticker, name, position_id: positionId } = alert
  return (
    <tr>
      <td className={CELL}>
        <DateText date={alert.happened_on} />
      </td>
      <td className={cn(CELL, "max-w-44 min-w-28")}>
        {ticker === null ? (
          name
        ) : (
          <>
            {positionId === null ? (
              <span className="font-semibold">{ticker}</span>
            ) : (
              <Link
                to={positionPath(positionId)}
                className="font-semibold underline-offset-2 hover:underline"
              >
                {ticker}
              </Link>
            )}
            {name !== ticker && (
              <span
                className="block truncate text-xs text-muted-foreground"
                title={name}
              >
                {name}
              </span>
            )}
          </>
        )}
      </td>
      <td className={CELL}>
        <LevelTag level={alert.level} isQuiet={!alert.is_current} />
      </td>
      <td className={cn(CELL, "max-w-160 min-w-72")}>
        {alert.trigger_name}
        <span className="block text-xs text-muted-foreground">
          {alert.sentence}
        </span>
      </td>
      <td className={CELL}>
        <DateText date={alert.first_logged_on} />
      </td>
      <td className={cn(CELL, "max-w-64 min-w-44")}>
        {alert.is_current ? (
          "current"
        ) : (
          <span className="text-muted-foreground">{alert.end_text}</span>
        )}
      </td>
      {after.map((own) => (
        <td
          key={own.sessions}
          className={cn(CELL, "text-right whitespace-nowrap tabular-nums")}
        >
          <Change after={own} />
        </td>
      ))}
    </tr>
  )
}

/** The change of the price, or why it is not known. */
function Change({ after: { change, text, date } }: { after: AlertAfter }) {
  return (
    <span
      title={`until ${formatDate(date)}`}
      className={cn(change === null && "text-muted-foreground")}
    >
      {change === null ? text : formatReturn(change)}
    </span>
  )
}
