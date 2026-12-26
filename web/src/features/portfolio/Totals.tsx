import type { Portfolio } from "@/api/types"
import { formatPrice } from "@/lib/format"

import { FigureList } from "./FigureList"
import { Gain } from "./Gain"

/** The whole portfolio in a row of figures, and what they leave out. */
export function Totals({ portfolio }: { portfolio: Portfolio }) {
  const { totals, currency, benchmark } = portfolio
  const { index } = totals
  return (
    <section aria-label="Totals" className="flex flex-col gap-2">
      <h2 className="text-sm font-semibold">
        Totals
        <span className="font-normal text-muted-foreground">, {currency}</span>
      </h2>
      <div className="text-sm">
        <FigureList
          label="Totals"
          figures={[
            {
              id: "invested",
              name: "Invested",
              note: "What the shares that you hold cost",
              value: formatPrice(totals.invested),
            },
            {
              id: "value",
              name: "Current value",
              value: formatPrice(totals.value),
            },
            {
              id: "unrealised",
              name: "Unrealised result",
              value: (
                <Gain
                  value={totals.unrealised}
                  fraction={totals.unrealised_return}
                />
              ),
            },
            {
              id: "realised",
              name: "Realised result",
              value: <Gain value={totals.realised} />,
            },
            {
              id: "index",
              name: `Result of the same money in ${benchmark}`,
              value: (
                <Gain
                  value={index?.result ?? null}
                  fraction={index?.result_return}
                />
              ),
            },
            {
              id: "difference",
              name: `Your result against ${benchmark}`,
              value: <Gain value={totals.index_difference} />,
            },
          ]}
        />
      </div>
      {totals.left_out.length > 0 && (
        <ul className="border-l-4 py-0.5 pl-3">
          {totals.left_out.map((sentence) => (
            <li key={sentence}>{sentence}</li>
          ))}
        </ul>
      )}
    </section>
  )
}
