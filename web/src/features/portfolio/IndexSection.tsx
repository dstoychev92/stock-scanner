import type { IndexComparison } from "@/api/types"
import { PageSection } from "@/components/PageSection"
import { formatPrice } from "@/lib/format"

import { DateText } from "./DateText"
import { FigureList } from "./FigureList"
import { Gain } from "./Gain"

/** The same money in the index on the same days, or why that is not known. */
export function IndexSection({
  index: { figures, until, difference, problem },
  benchmark,
}: {
  index: IndexComparison
  benchmark: string
}) {
  return (
    <PageSection text={{ name: `The same money in ${benchmark}` }}>
      {problem !== null && <p className="border-l-4 py-0.5 pl-3">{problem}</p>}
      {figures && (
        <FigureList
          label={`The same money in ${benchmark}`}
          figures={[
            {
              id: "paid_in",
              name: "Paid in",
              value: formatPrice(figures.paid_in),
            },
            {
              id: "paid_out",
              name: "Paid out",
              value: formatPrice(figures.paid_out),
            },
            {
              id: "value",
              name: "Worth",
              value: formatPrice(figures.value),
            },
            {
              id: "until",
              name: "On",
              value: until !== null && <DateText date={until} />,
            },
            {
              id: "result",
              name: "Result",
              value: (
                <Gain value={figures.result} fraction={figures.result_return} />
              ),
            },
            {
              id: "difference",
              name: `This position against ${benchmark}`,
              value: <Gain value={difference} />,
            },
          ]}
        />
      )}
    </PageSection>
  )
}
