import type { Meta } from "@/api/types"
import { MARK_TAG } from "@/components/markTag"

import { RowHint } from "./RowHint"

interface UnrankedTagsProps {
  meta: Meta
  isOutsideList: boolean
  /** Ids of the filters that the stock fails. */
  failedFilters?: string[]
}

/** The marks of a stock that is in the table only because it is held, with the reasons. */
export function UnrankedTags({
  meta,
  isOutsideList,
  failedFilters = [],
}: UnrankedTagsProps) {
  const reasons = meta.exclusion_reasons
    .filter(({ id }) => failedFilters.includes(id))
    .map(({ name }) => name)
    .join(", ")
  return (
    <>
      {isOutsideList && <Mark flag={meta.held.outside_list} />}
      {reasons !== "" && (
        <Mark flag={meta.held.fails_filters} reasons={reasons} />
      )}
    </>
  )
}

function Mark({
  flag: { id, name, description },
  reasons,
}: {
  flag: Meta["held"]["outside_list"]
  reasons?: string
}) {
  const title = reasons === undefined ? name : `${name}: ${reasons}`
  return (
    <RowHint
      label={`${id}: ${title}`}
      className={MARK_TAG}
      text={
        <>
          <p>
            <strong>{title}</strong>
          </p>
          <p>{description}</p>
        </>
      }
    >
      {id}
    </RowHint>
  )
}
