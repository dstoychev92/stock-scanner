import type { Meta, ScanRow } from "@/api/types"
import { cn } from "@/lib/utils"

import { hasExplanation } from "./filterStocks"
import { RowHint } from "./RowHint"

/** The mark of a stock with an explanation, a dashed one for a sample. */
export function ExplanationTag({ row, meta }: { row: ScanRow; meta: Meta }) {
  if (!hasExplanation(row)) return null
  const isSample = row.explanation?.is_sample
  const { id, name, description } = isSample
    ? meta.explanation.sample_flag
    : meta.explanation.flag
  return (
    <RowHint
      label={`${id}: ${name}`}
      className={cn(
        "shrink-0 border border-foreground/60 px-1 text-[10px] leading-3.5 font-semibold",
        isSample && "border-dashed font-normal text-muted-foreground"
      )}
      text={
        <>
          <p>
            <strong>{name}</strong>
          </p>
          <p>{description}</p>
        </>
      }
    >
      {id}
    </RowHint>
  )
}
