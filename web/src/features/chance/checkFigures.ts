/** The names and meanings of the figures of the check. */

import type { Meta } from "@/api/types"

export function figureTexts(meta: Meta) {
  return (id: string) => {
    const figure = meta.chance.figures.find((entry) => entry.id === id)
    return { name: figure?.name ?? id, hint: figure?.description }
  }
}
