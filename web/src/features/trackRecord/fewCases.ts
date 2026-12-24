import type { TrackRecord } from "@/api/types"

/**
 * Which figures are too few to judge by, and their mark. Those without any case are dashes and
 * need none.
 */
export function fewCasesOf({ texts }: TrackRecord) {
  return {
    isFew: (figures: { cases: number; enough_cases: boolean }) =>
      figures.cases > 0 && !figures.enough_cases,
    mark: texts.too_few_cases,
  }
}
