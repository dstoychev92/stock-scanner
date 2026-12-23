import type { Meta, Scan } from "@/api/types"
import { formatCount } from "@/lib/format"

interface ExclusionCountsProps {
  scan: Scan
  meta: Meta
}

/** How many stocks each reason excludes. A stock can have several reasons. */
export function ExclusionCounts({ scan, meta }: ExclusionCountsProps) {
  return (
    <section aria-label="Reasons for exclusion">
      <dl className="flex flex-wrap gap-x-5 gap-y-1">
        {meta.exclusion_reasons.map(({ id, name }) => (
          <div key={id} className="flex gap-1.5">
            <dt className="text-muted-foreground">{name}</dt>
            <dd className="font-medium tabular-nums">
              {formatCount(scan.counts.excluded_by_reason[id] ?? 0)}
            </dd>
          </div>
        ))}
      </dl>
    </section>
  )
}
