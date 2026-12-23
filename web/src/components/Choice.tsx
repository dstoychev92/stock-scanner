import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"

interface ChoiceProps<T extends string> {
  /** What is chosen, for screen readers. */
  label: string
  options: { id: T; name: string }[]
  value: T
  onChange: (value: T) => void
}

/** A row of buttons of which exactly one is on. */
export function Choice<T extends string>({
  label,
  options,
  value,
  onChange,
}: ChoiceProps<T>) {
  return (
    <ToggleGroup
      type="single"
      size="sm"
      variant="outline"
      spacing={0}
      aria-label={label}
      value={value}
      onValueChange={(id) => {
        // Empty after a click on the one that is on already: it stays on.
        const option = options.find((entry) => entry.id === id)
        if (option) onChange(option.id)
      }}
    >
      {options.map(({ id, name }) => (
        <ToggleGroupItem
          key={id}
          value={id}
          className="font-normal text-muted-foreground data-[state=on]:font-medium data-[state=on]:text-foreground"
        >
          {name}
        </ToggleGroupItem>
      ))}
    </ToggleGroup>
  )
}
