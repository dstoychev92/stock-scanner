import type { Meta, ScanRow } from "@/api/types"
import { Hint } from "@/components/Hint"
import { formatPrice } from "@/lib/format"

interface InvalidationLevelProps {
  level: ScanRow["invalidation"]
  meta: Meta
}

/** The price below which the setup of a stock has failed. */
export function InvalidationLevel({ level, meta }: InvalidationLevelProps) {
  const { name, description, none } = meta.invalidation
  return (
    <p>
      <Hint text={description}>{name}</Hint>:{" "}
      {level ? (
        <>
          <span className="font-medium tabular-nums">
            {formatPrice(level.price)}
          </span>{" "}
          ({level.name})
        </>
      ) : (
        <span className="text-muted-foreground">{none}</span>
      )}
    </p>
  )
}
