interface DefinitionRowsProps {
  rows: { id: string; name: string; value: string }[]
}

/** A compact list of names with their values on the right. */
export function DefinitionRows({ rows }: DefinitionRowsProps) {
  return (
    <dl className="divide-y">
      {rows.map((row) => (
        <div key={row.id} className="flex justify-between gap-4 py-1">
          <dt className="text-muted-foreground">{row.name}</dt>
          <dd className="font-medium tabular-nums">{row.value}</dd>
        </div>
      ))}
    </dl>
  )
}
