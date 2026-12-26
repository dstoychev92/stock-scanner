import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectLabel,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"

// The select needs a value for "no filter", and nothing to choose is called this.
const ALL = "*"

interface FilterSelectProps<T extends string> {
  label: string
  /** The name of the choice that filters nothing. */
  all: string
  /** The other choices, in parts that may have a heading. */
  parts: { name?: string; options: { id: T; name: string }[] }[]
  value: T | null
  onChange: (value: T | null) => void
}

/** A choice among many, or none of them. */
export function FilterSelect<T extends string>({
  label,
  all,
  parts,
  value,
  onChange,
}: FilterSelectProps<T>) {
  const options = parts.flatMap((part) => part.options)
  return (
    <Select
      value={value ?? ALL}
      onValueChange={(chosen) => {
        onChange(options.find((option) => option.id === chosen)?.id ?? null)
      }}
    >
      <SelectTrigger
        size="sm"
        aria-label={label}
        // The full name of a choice that is cut off.
        title={options.find(({ id }) => id === value)?.name}
        // So narrow that the toolbar stays on one row at 1600 px with a filter set.
        className="max-w-36 text-[13px]"
      >
        {/* A sector from an old link may not be in this scan. */}
        <SelectValue placeholder={value} />
      </SelectTrigger>
      <SelectContent position="popper">
        <SelectItem value={ALL}>{all}</SelectItem>
        {parts.map((part, index) => (
          <SelectGroup key={index} className="p-0">
            {part.name && <SelectLabel>{part.name}</SelectLabel>}
            {part.options.map((option) => (
              <SelectItem key={option.id} value={option.id}>
                {option.name}
              </SelectItem>
            ))}
          </SelectGroup>
        ))}
      </SelectContent>
    </Select>
  )
}
