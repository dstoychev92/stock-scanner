import { useMeta } from "@/api/queries"
import type { Scan } from "@/api/types"
import { formatCount } from "@/lib/format"

/** How many stocks were rated, and why the others were not. */
export function ScanSummary({ scan }: { scan: Scan }) {
  const meta = useMeta()
  const { members, rated, excluded, excluded_by_reason } = scan.counts
  const reasons = (meta.data?.exclusion_reasons ?? []).map(({ id, name }) => ({
    id,
    name,
    count: excluded_by_reason[id] ?? 0,
  }))
  return (
    <section aria-label="Scan summary" className="flex flex-col gap-1">
      <dl className="flex flex-wrap gap-x-6 gap-y-1">
        <Count name="Stocks" value={members} />
        <Count name="Rated" value={rated} />
        <Count name="Excluded" value={excluded} />
        {reasons.map(({ id, name, count }) => (
          <Count key={id} name={name} value={count} isDetail />
        ))}
      </dl>
      {scan.timing_only && (
        <p className="text-muted-foreground">
          Ratings are timing-only: company quality is not part of them yet.
        </p>
      )}
    </section>
  )
}

interface CountProps {
  name: string
  value: number
  isDetail?: boolean
}

function Count({ name, value, isDetail = false }: CountProps) {
  return (
    <div
      className={
        isDetail ? "flex gap-1.5 text-muted-foreground" : "flex gap-1.5"
      }
    >
      <dt>{name}</dt>
      <dd className="font-medium tabular-nums">{formatCount(value)}</dd>
    </div>
  )
}
