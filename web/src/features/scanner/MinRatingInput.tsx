import { useState } from "react"

import { Input } from "@/components/ui/input"

import { parseMinRating } from "./view"

interface MinRatingInputProps {
  value: number
  onChange: (value: number) => void
}

/** The lowest rating to show, 0 to 100; empty shows all. */
export function MinRatingInput({ value, onChange }: MinRatingInputProps) {
  // The text while typing, such as "7." on the way to "7.5".
  const [text, setText] = useState(value > 0 ? String(value) : "")
  if (parseMinRating(text) !== value) setText(value > 0 ? String(value) : "")
  return (
    <label className="flex items-center gap-1.5 text-muted-foreground">
      Min rating
      <Input
        type="number"
        inputMode="decimal"
        min={0}
        max={100}
        step={5}
        placeholder="0"
        className="h-7 w-16 text-[13px] text-foreground tabular-nums md:text-[13px]"
        value={text}
        onChange={(event) => {
          const rating = parseMinRating(event.target.value)
          // Beyond the scale: show the limit that applies.
          const isOutside =
            event.target.value !== "" && Number(event.target.value) !== rating
          setText(isOutside ? String(rating) : event.target.value)
          onChange(rating)
        }}
      />
    </label>
  )
}
