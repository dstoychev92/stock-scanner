import type { Explanation } from "@/api/types"
import { Hint } from "@/components/Hint"
import { DASH, formatCount, formatShare } from "@/lib/format"

/** The base rate that was shown with an outlook. The hint says which past days it is from. */
export function OutlookBaseRate({
  outlook,
}: {
  outlook: Explanation["outlook"]
}) {
  const { base_rate: rate, base_rate_text: text } = outlook
  return (
    <Hint text={text} className="tabular-nums">
      {rate === null
        ? DASH
        : `${formatShare(rate.percent / 100)} of ${formatCount(rate.cases)} cases`}
    </Hint>
  )
}
