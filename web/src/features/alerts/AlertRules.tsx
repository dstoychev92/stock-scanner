import type { AlertRule, Meta } from "@/api/types"
import { cn } from "@/lib/utils"

import { LevelTag } from "./LevelTag"

const HEADINGS = ["Alert", "Rule", "How long", "Suggested"]
const CELL = "border-b px-2 py-1 text-left align-top"

interface AlertRulesProps {
  rules: AlertRule[]
  meta: Meta
}

/** Every rule that can raise an alert, by level. Closed until it is asked for. */
export function AlertRules({ rules, meta }: AlertRulesProps) {
  return (
    <details>
      <summary className="cursor-pointer text-sm font-semibold">
        How alerts work
      </summary>
      <div className="mt-2 max-w-[100rem] border-t">
        <table
          aria-label="How alerts work"
          className="border-separate border-spacing-0"
        >
          <thead>
            <tr>
              {HEADINGS.map((heading) => (
                <th
                  key={heading}
                  scope="col"
                  className={cn(CELL, "font-medium whitespace-nowrap")}
                >
                  {heading}
                </th>
              ))}
            </tr>
          </thead>
          {meta.alert_levels.map(({ id, name, description }) => (
            <tbody key={id} aria-label={name}>
              <tr>
                <th
                  scope="rowgroup"
                  colSpan={HEADINGS.length}
                  className={cn(CELL, "pt-3 font-normal")}
                >
                  <span className="flex items-center gap-2">
                    <LevelTag level={id} />
                    <span className="text-muted-foreground">{description}</span>
                  </span>
                </th>
              </tr>
              {rules
                .filter(({ level }) => level === id)
                .map((rule) => (
                  <tr key={rule.trigger}>
                    <th
                      scope="row"
                      className={cn(CELL, "min-w-44 font-medium")}
                    >
                      {rule.name}
                    </th>
                    <td className={cn(CELL, "w-2/5")}>{rule.rule}</td>
                    <td className={CELL}>{rule.duration}</td>
                    <td className={cn(CELL, "w-1/3")}>{rule.action.text}</td>
                  </tr>
                ))}
            </tbody>
          ))}
        </table>
      </div>
    </details>
  )
}
