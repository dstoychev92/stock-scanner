import { Search } from "lucide-react"

import type { Meta } from "@/api/types"
import { Choice } from "@/components/Choice"
import { Hint } from "@/components/Hint"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectLabel,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Toggle } from "@/components/ui/toggle"
import { formatCount } from "@/lib/format"

import { MinRatingInput } from "./MinRatingInput"
import { rankedBy, type ScannerView, strategyFilters } from "./view"

// The select needs a value for "no filter", and no sector or group is called this.
const ALL = "*"

interface ToolbarProps {
  meta: Meta
  view: ScannerView
  onChange: (change: Partial<ScannerView>) => void
  sectors: string[]
  ratedCount: number
  excludedCount: number
  /** How many stocks of the current list match the filters. */
  shownCount: number
  /** How many rated stocks have no quality rating. */
  signsOnlyCount: number
  /** Whether none of them has one. */
  isSignsOnly: boolean
  /** Whether any filter that applies to the current list is set. */
  isFiltered: boolean
  onClear: () => void
}

/** Which stocks the table shows and in which order. */
export function Toolbar({
  meta,
  view,
  onChange,
  sectors,
  ratedCount,
  excludedCount,
  shownCount,
  signsOnlyCount,
  isSignsOnly,
  isFiltered,
  onClear,
}: ToolbarProps) {
  const total = view.showExcluded ? excludedCount : ratedCount
  const signsOnlyName = meta.rating.signs_only.name
  return (
    <section
      aria-label="Filters"
      className="flex flex-wrap items-center gap-x-2 gap-y-2"
    >
      <Choice
        label="List"
        options={[
          { id: "rated", name: `Rated (${formatCount(ratedCount)})` },
          { id: "excluded", name: `Excluded (${formatCount(excludedCount)})` },
        ]}
        value={view.showExcluded ? "excluded" : "rated"}
        onChange={(list) => {
          onChange({ showExcluded: list === "excluded" })
        }}
      />
      {!view.showExcluded && (
        <div className="flex items-center gap-1.5">
          <span className="text-muted-foreground">Rank by</span>
          <Choice
            label="Rank by"
            options={meta.orders}
            value={view.rankBy}
            onChange={(order) => {
              onChange(rankedBy(view, order))
            }}
          />
        </div>
      )}
      {/* The first to give way when the row gets tight. */}
      <div className="relative max-w-52 min-w-24 flex-[1_1_6rem]">
        <Search
          aria-hidden
          className="pointer-events-none absolute top-1/2 left-2 size-3.5 -translate-y-1/2 text-muted-foreground"
        />
        <Input
          type="search"
          aria-label="Search by ticker or company name"
          placeholder="Ticker or name"
          className="h-7 pl-7 text-[13px] md:text-[13px]"
          value={view.search}
          onChange={(event) => {
            onChange({ search: event.target.value })
          }}
          onKeyDown={(event) => {
            // Escape clears the text first; only then it closes the details.
            if (event.key !== "Escape" || view.search === "") return
            event.preventDefault()
            onChange({ search: "" })
          }}
        />
      </div>
      <FilterSelect
        label="Sector"
        all="All sectors"
        parts={[
          { options: sectors.map((sector) => ({ id: sector, name: sector })) },
        ]}
        value={view.sector}
        onChange={(sector) => {
          onChange({ sector })
        }}
      />
      {!view.showExcluded && (
        <FilterSelect
          label="Signals"
          all="Any signals"
          parts={meta.sign_kinds.map(({ id, name }) => ({
            name,
            options:
              id === "warning"
                ? meta.signals.filter(({ kind }) => kind === id)
                : meta.signal_groups,
          }))}
          value={view.group ?? view.warning}
          onChange={(chosen) => {
            const group = meta.signal_groups.find(({ id }) => id === chosen)
            onChange(
              group || chosen === null
                ? { group: group?.id ?? null, warning: null }
                : { group: null, warning: chosen, withoutWarnings: false }
            )
          }}
        />
      )}
      {!view.showExcluded && (
        <FilterToggle
          pressed={view.withoutWarnings}
          onChange={(withoutWarnings) => {
            onChange({
              withoutWarnings,
              warning: withoutWarnings ? null : view.warning,
            })
          }}
        >
          No warning signs
        </FilterToggle>
      )}
      {!view.showExcluded && (
        <FilterSelect
          label="Best strategy"
          all="Any strategy"
          parts={[{ options: strategyFilters(meta) }]}
          value={view.bestStrategy}
          onChange={(bestStrategy) => {
            onChange({ bestStrategy })
          }}
        />
      )}
      {!view.showExcluded && (
        <FilterToggle
          pressed={view.withExplanation}
          onChange={(withExplanation) => {
            onChange({ withExplanation })
          }}
        >
          Explained
        </FilterToggle>
      )}
      {/* Together, so that the count never wraps to a line of its own. */}
      <div className="flex flex-wrap items-center gap-x-2 gap-y-2">
        {!view.showExcluded && (
          <MinRatingInput
            value={view.minRating}
            onChange={(minRating) => {
              onChange({ minRating })
            }}
          />
        )}
        <p role="status" className="text-muted-foreground tabular-nums">
          {formatCount(shownCount)} of {formatCount(total)}
        </p>
        {signsOnlyCount > 0 && (
          <Hint
            text={
              isSignsOnly
                ? meta.rating.all_signs_only
                : meta.rating.signs_only.description
            }
            className="text-xs whitespace-nowrap text-muted-foreground"
          >
            {isSignsOnly
              ? signsOnlyName
              : `${formatCount(signsOnlyCount)} ${signsOnlyName.toLowerCase()}`}
          </Hint>
        )}
        {isFiltered && (
          <Button
            size="sm"
            variant="ghost"
            aria-label="Clear filters"
            onClick={onClear}
          >
            Clear
          </Button>
        )}
      </div>
    </section>
  )
}

interface FilterToggleProps {
  pressed: boolean
  onChange: (pressed: boolean) => void
  children: string
}

function FilterToggle({ pressed, onChange, children }: FilterToggleProps) {
  return (
    <Toggle
      size="sm"
      variant="outline"
      pressed={pressed}
      onPressedChange={onChange}
      className="font-normal text-muted-foreground data-[state=on]:font-medium data-[state=on]:text-foreground"
    >
      {children}
    </Toggle>
  )
}

interface FilterSelectProps<T extends string> {
  label: string
  /** The name of the choice that filters nothing. */
  all: string
  /** The other choices, in parts that may have a heading. */
  parts: { name?: string; options: { id: T; name: string }[] }[]
  value: T | null
  onChange: (value: T | null) => void
}

function FilterSelect<T extends string>({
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
        className="max-w-48 text-[13px]"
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
