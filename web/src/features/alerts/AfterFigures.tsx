import type { AlertTriggerFigures } from "@/api/types"
import { Hint } from "@/components/Hint"
import {
  formatCount,
  formatReturn,
  formatSessionCount,
  formatShare,
} from "@/lib/format"
import { cn } from "@/lib/utils"

type After = AlertTriggerFigures["after"][number]

const COLUMNS = [
  { name: "Known", value: ({ known }: After) => formatCount(known) },
  { name: "Average", value: (after: After) => formatReturn(after.mean_change) },
  {
    name: "Median",
    value: (after: After) => formatReturn(after.median_change),
  },
  { name: "Fell", value: (after: After) => formatShare(after.fell_share) },
]
const CELL = "border-b px-2 py-1 whitespace-nowrap"
const NUMBER = cn(CELL, "text-right tabular-nums")

/** What the price did after the alerts of each trigger. Too few are shown, but marked. */
export function AfterFigures({ figures }: { figures: AlertTriggerFigures[] }) {
  const horizons = figures[0]?.after ?? []
  // One text for all: the limit is a setting.
  const fewText = figures
    .flatMap(({ after }) => after)
    .find((after) => after.known > 0 && !after.enough_alerts)?.few_text
  return (
    <>
      <div className="relative max-w-full overflow-x-auto border-y">
        <table
          aria-label="What the price did afterwards"
          className="border-separate border-spacing-0"
        >
          <thead>
            <tr>
              <td colSpan={2} />
              {horizons.map(({ sessions }) => (
                <th
                  key={sessions}
                  scope="colgroup"
                  colSpan={COLUMNS.length + 1}
                  className="border-l px-2 pt-1 pl-4 text-left font-medium"
                >
                  After {formatSessionCount(sessions)}
                </th>
              ))}
            </tr>
            <tr>
              <th scope="col" className={cn(CELL, "text-left font-medium")}>
                Alert
              </th>
              <th scope="col" className={cn(NUMBER, "font-medium")}>
                Alerts
              </th>
              {horizons.map(({ sessions }) => [
                ...COLUMNS.map(({ name }, index) => (
                  <th
                    key={`${sessions} ${name}`}
                    scope="col"
                    className={cn(
                      NUMBER,
                      "min-w-20 font-medium",
                      index === 0 && "border-l"
                    )}
                  >
                    {name}
                  </th>
                )),
                <td
                  key={`${sessions} mark`}
                  className={cn(CELL, "min-w-18")}
                />,
              ])}
            </tr>
          </thead>
          <tbody className="[&>tr:last-child>*]:border-b-0">
            {figures.map(({ trigger, name, alerts, after }) => (
              <tr key={trigger}>
                <th scope="row" className={cn(CELL, "text-left font-normal")}>
                  {name}
                </th>
                <td className={NUMBER}>{formatCount(alerts)}</td>
                {after.map((own) => {
                  const isFew = own.known > 0 && !own.enough_alerts
                  return [
                    ...COLUMNS.map((column, index) => (
                      <td
                        key={`${own.sessions} ${column.name}`}
                        className={cn(
                          NUMBER,
                          isFew && "text-muted-foreground",
                          index === 0 && "border-l"
                        )}
                      >
                        {column.value(own)}
                      </td>
                    )),
                    <td
                      key={`${own.sessions} mark`}
                      className={cn(
                        CELL,
                        "text-xs text-muted-foreground italic"
                      )}
                    >
                      {isFew && <Hint text={own.few_text}>too few</Hint>}
                    </td>,
                  ]
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {fewText != null && (
        <p className="text-xs text-muted-foreground">Marked: {fewText}</p>
      )}
    </>
  )
}
