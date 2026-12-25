import { useLatestBacktest } from "@/api/queries"
import type { SignalInfo } from "@/api/types"

/** What a sign means and what followed it in the past, for the tooltip of its badge. */
export function SignText({ sign }: { sign: SignalInfo }) {
  const { data: backtest } = useLatestBacktest()
  const past = backtest?.subjects.find(({ signal }) => signal === sign.id)?.past
  return (
    <div className="flex flex-col gap-1">
      <p>
        <strong>{sign.name}.</strong> {sign.description}
      </p>
      {past && <p>{past}</p>}
    </div>
  )
}
