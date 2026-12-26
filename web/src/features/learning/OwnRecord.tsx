import type { Learning } from "@/api/types"
import { SideBySideTable } from "@/features/trackRecord/SideBySideTable"
import { fewCasesOf } from "@/features/trackRecord/fewCases"
import { formatCount, formatSessionCount } from "@/lib/format"

import { Reason } from "./Reason"

/** What the AI model is told about its own outlooks, or why it is told nothing. */
export function OwnRecord({ learning }: { learning: Learning }) {
  const { own_record: record, texts } = learning
  if (!record.given) return <Reason>{record.text}</Reason>
  return (
    <>
      <p>{record.text}</p>
      <SideBySideTable
        label={texts.own_record.name}
        rowHeading="Horizon, stated"
        rows={record.bands.map(
          ({ horizon_sessions: horizon, name }) =>
            `${formatSessionCount(horizon)}, ${name}`
        )}
        sides={[{ name: null, values: record.bands }]}
        columns={[
          {
            name: "Cases",
            cell: ({ cases }) => formatCount(cases),
            className: "w-20",
          },
          {
            name: "Came true",
            cell: ({ came_true: count }) => formatCount(count),
            className: "w-24",
          },
        ]}
        fewCases={fewCasesOf(texts.too_few_cases)}
      />
    </>
  )
}
