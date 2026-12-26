import type { ReactNode } from "react"

export interface NamedFigure {
  id: string
  name: string
  note?: string | undefined
  value: ReactNode
}

/** Figures side by side, each below its name. */
export function FigureList({
  label,
  figures,
}: {
  label: string
  figures: NamedFigure[]
}) {
  return (
    <dl aria-label={label} className="flex flex-wrap gap-x-9 gap-y-3">
      {figures.map(({ id, name, note, value }) => (
        <div key={id} title={note}>
          <dt className="text-xs text-muted-foreground">{name}</dt>
          <dd className="font-medium tabular-nums">{value}</dd>
        </div>
      ))}
    </dl>
  )
}
