import type { Meta, ScanRow } from "@/api/types"
import { MARK_TAG, SAMPLE_TAG } from "@/components/markTag"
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
      className={cn(MARK_TAG, isSample && SAMPLE_TAG)}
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
