import { type ComponentProps, useContext } from "react"

import { Button } from "@/components/ui/button"

import { CurrentRowContext, HasCurrentRowContext } from "./currentRow"

/** A button in a table row. Once the keys act on a row, only its buttons are tab stops. */
export function RowButton(props: ComponentProps<typeof Button>) {
  const isInCurrentRow = useContext(CurrentRowContext)
  const hasCurrentRow = useContext(HasCurrentRowContext)
  return (
    <Button
      size="xs"
      tabIndex={hasCurrentRow && !isInCurrentRow ? -1 : 0}
      {...props}
    />
  )
}
