/** What the track record page shows, and its form in the URL. */

import type { TrackRecord } from "@/api/types"

export interface TrackRecordView {
  /** The id of the AI model whose outlooks count, or that of all together. */
  model: string
  /** The sessions of the calibration; null for all horizons together. */
  horizon: number | null
}

export function viewFromUrl(
  params: URLSearchParams,
  { models, horizons }: TrackRecord
): TrackRecordView {
  const horizon = Number(params.get("horizon"))
  return {
    model:
      models.find(({ id }) => id === params.get("model"))?.id ??
      allModels(models),
    horizon:
      horizons.find((entry) => entry.horizon === horizon)?.horizon ?? null,
  }
}

/** Only what differs from the defaults, so that the address stays short. */
export function viewToUrl(
  { model, horizon }: TrackRecordView,
  { models }: TrackRecord
): URLSearchParams {
  const params = new URLSearchParams()
  if (model !== allModels(models)) params.set("model", model)
  if (horizon !== null) params.set("horizon", String(horizon))
  return params
}

/** The API sends all models together first. */
function allModels(models: TrackRecord["models"]): string {
  return models[0]?.id ?? ""
}
