/** What the page about the chance model shows, and its form in the URL. */

import type { ChanceModel, TimeSpan } from "@/api/types"

export interface ChanceView {
  /** The time span that the check and the breakouts are shown for. */
  span: TimeSpan
}

export function viewFromUrl(
  params: URLSearchParams,
  { horizons }: ChanceModel
): ChanceView {
  return {
    span:
      horizons.find(({ span }) => span === params.get("span"))?.span ??
      firstSpan(horizons),
  }
}

/** Only what differs from the default, so that the address stays short. */
export function viewToUrl(
  { span }: ChanceView,
  { horizons }: ChanceModel
): URLSearchParams {
  const params = new URLSearchParams()
  if (span !== firstSpan(horizons)) params.set("span", span)
  return params
}

/** The API sends the shortest first. */
function firstSpan(horizons: ChanceModel["horizons"]): TimeSpan {
  return horizons[0]?.span ?? "short"
}
