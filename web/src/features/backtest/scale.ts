/** The range of a column of bars. It always contains zero. */
export interface Scale {
  min: number
  max: number
}

export function scaleOf(values: (number | null)[]): Scale {
  const known = values.filter((value) => value !== null)
  return { min: Math.min(0, ...known), max: Math.max(0, ...known) }
}
