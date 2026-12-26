import type { Learning } from "@/api/types"
import { Hint } from "@/components/Hint"
import { Button } from "@/components/ui/button"
import { formatLocalTime, formatPartWeight } from "@/lib/format"
import { cn } from "@/lib/utils"

import type { DecisionActions } from "./actions"
import { Part } from "./Part"
import { Reason } from "./Reason"

const HEADINGS = ["Strategy", "Part", "In effect", "Settings file"]
const CELL = "border-b px-2 py-1 text-left align-baseline"

/** Every weight beside the one of the settings file, and the changes that can be taken back. */
export function WeightsInEffect({
  learning,
  isBusy,
  onAsk,
}: { learning: Learning } & DecisionActions) {
  const { texts, weights, weights_versions: versions } = learning
  return (
    <>
      <div className="max-w-full overflow-x-auto border-y">
        <table
          aria-label={texts.weights.name}
          className="border-separate border-spacing-0"
        >
          <thead>
            <tr>
              {HEADINGS.map((heading, index) => (
                <th
                  key={heading}
                  scope="col"
                  className={cn(CELL, "font-medium", index > 1 && "text-right")}
                >
                  {heading}
                </th>
              ))}
              <td className={cn(CELL, "w-24")} />
            </tr>
          </thead>
          <tbody className="[&>tr:last-child>*]:border-b-0">
            {weights.map((own) => (
              <tr key={`${own.strategy} ${own.part}`}>
                <td className={cn(CELL, "w-32 text-muted-foreground")}>
                  {own.strategy_name}
                </td>
                <th scope="row" className={cn(CELL, "w-44 font-normal")}>
                  {own.name}
                </th>
                <td
                  className={cn(
                    CELL,
                    "text-right tabular-nums",
                    own.is_changed && "font-semibold"
                  )}
                >
                  {formatPartWeight(own.weight)}
                </td>
                <td className={cn(CELL, "text-right tabular-nums")}>
                  {formatPartWeight(own.default)}
                </td>
                <td className={cn(CELL, "text-xs")}>
                  {own.is_changed && (
                    <Hint text={texts.changed_weight.description}>
                      {texts.changed_weight.name}
                    </Hint>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Part name="Changes">
        {learning.no_changes_text !== null && (
          <Reason>{learning.no_changes_text}</Reason>
        )}
        {versions.length > 0 && (
          <ol
            aria-label="Changes"
            className="w-full max-w-5xl divide-y border-y"
          >
            {versions.map((own) => (
              <li key={own.version} className="flex items-start gap-4 py-1.5">
                <span className="w-18 shrink-0">Version {own.version}</span>
                <time
                  dateTime={own.created_at}
                  className="w-36 shrink-0 text-muted-foreground tabular-nums"
                >
                  {formatLocalTime(own.created_at)}
                </time>
                <span>{own.text}</span>
                {own.undo_question !== null && (
                  <Button
                    size="xs"
                    variant="outline"
                    className="ml-auto"
                    aria-label={`Take back version ${own.version}`}
                    disabled={isBusy}
                    onClick={() => {
                      onAsk({
                        title: "Take back this change?",
                        text: own.undo_question ?? "",
                        action: "Take back",
                        decision: { kind: "undo", id: own.version },
                      })
                    }}
                  >
                    Take back
                  </Button>
                )}
              </li>
            ))}
          </ol>
        )}
      </Part>
    </>
  )
}
