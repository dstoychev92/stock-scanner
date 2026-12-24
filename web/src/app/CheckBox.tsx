import { useEffect, useRef, useState } from "react"

import { isNotFound } from "@/api/client"
import { useCheckError, useRunningCheck } from "@/api/queries"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { useStartCheck } from "@/features/check/useStartCheck"

/** The search box for any ticker. Enter and the button check that stock. */
export function CheckBox() {
  const [text, setText] = useState("")
  const input = useRef<HTMLInputElement>(null)
  const isRunning = useRunningCheck() !== null
  const start = useStartCheck()

  // An unknown ticker was probably misspelt: ready to type it again.
  const error = useCheckError()
  useEffect(() => {
    if (!isNotFound(error)) return
    input.current?.focus()
    input.current?.select()
  }, [error])

  return (
    <form
      role="search"
      className="flex items-center gap-1"
      onSubmit={(event) => {
        event.preventDefault()
        // A slash would end the address. Share classes are written with a dot here.
        const ticker = text.trim().toUpperCase().replaceAll("/", ".")
        if (ticker !== "" && !isRunning) start(ticker)
      }}
    >
      <Input
        ref={input}
        aria-label="Ticker to check"
        placeholder="Ticker"
        autoComplete="off"
        spellCheck={false}
        className="h-7 w-20 px-2 text-[13px] uppercase placeholder:normal-case md:text-[13px]"
        value={text}
        onFocus={(event) => {
          event.target.select()
        }}
        onChange={(event) => {
          setText(event.target.value)
        }}
      />
      <Button type="submit" size="sm" variant="outline" disabled={isRunning}>
        Check stock
      </Button>
    </form>
  )
}
