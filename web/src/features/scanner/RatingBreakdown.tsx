import type { Meta, ScanRow } from "@/api/types"
import { Hint } from "@/components/Hint"
import { ScoreBar } from "@/components/ScoreBar"
import { formatScore } from "@/lib/format"

import { SignList } from "./SignList"

interface RatingBreakdownProps {
  row: ScanRow
  meta: Meta
}

/** The scores of the signal groups with their signals. */
export function RatingBreakdown({ row, meta }: RatingBreakdownProps) {
  return (
    <section aria-label="Signals by group" className="flex flex-col gap-2">
      <h3 className="font-semibold">Signals by group</h3>
      <ul className="divide-y border-y">
        {meta.signal_groups.map((group) => (
          <li key={group.id} className="flex flex-col gap-0.5 py-1">
            <GroupScore
              name={group.name}
              score={row.group_scores[group.id] ?? null}
            />
            <SignList
              signs={meta.signals.filter((sign) => sign.group === group.id)}
              active={row.signals}
            />
          </li>
        ))}
      </ul>
    </section>
  )
}

/** Which warning signs are there today. They belong to no group and change no rating. */
export function WarningSigns({ row, meta }: RatingBreakdownProps) {
  const kind = meta.sign_kinds.find(({ id }) => id === "warning")
  if (!kind) return null
  return (
    <section aria-label={kind.name} className="flex flex-col gap-2">
      <h3 className="font-semibold">
        <Hint text={kind.description}>{kind.name}</Hint>
      </h3>
      {row.warnings === null ? (
        <p className="text-muted-foreground">
          Warning signs were not stored with this scan.
        </p>
      ) : (
        <SignList
          signs={meta.signals.filter((sign) => sign.kind === kind.id)}
          active={row.warnings}
        />
      )}
    </section>
  )
}

function GroupScore({ name, score }: { name: string; score: number | null }) {
  return (
    <div className="flex items-center gap-2">
      <span className="w-28 shrink-0">{name}</span>
      <ScoreBar score={score} />
      <span className="w-8 text-right font-medium tabular-nums">
        {formatScore(score)}
      </span>
    </div>
  )
}
