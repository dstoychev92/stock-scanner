import { type ReactNode, type Ref } from "react"

import { Input } from "@/components/ui/input"

import { FormField } from "./FormField"
import { readNumber } from "./readNumber"
import { INPUT } from "./styles"

interface NumberFieldProps {
  label: string
  value: string
  onChange: (value: string) => void
  /** Whether the form was sent, so that a wrong value is pointed out. */
  isChecked: boolean
  /** Whether it can stay empty. */
  isOptional?: boolean
  hint?: ReactNode
  /** Beside the input. */
  beside?: ReactNode
  inputRef?: Ref<HTMLInputElement>
}

/** A field for a number. A typed comma counts as a decimal point, and the field says so. */
export function NumberField({
  label,
  value,
  onChange,
  isChecked,
  isOptional = false,
  hint,
  beside,
  inputRef,
}: NumberFieldProps) {
  const read = readNumber(value)
  const isEmpty = value.trim() === ""
  const isWrong = read === null && !(isEmpty && (isOptional || !isChecked))
  return (
    <FormField
      label={label}
      problem={
        !isWrong
          ? undefined
          : isEmpty
            ? "Type a number."
            : "Type a number such as 1250.50, without separators for thousands."
      }
      hint={
        <>
          {read !== null && value.includes(",") && (
            <p>The comma is read as a decimal point: {read}</p>
          )}
          {hint}
        </>
      }
    >
      {(props) => (
        <div className="flex items-center gap-2">
          <Input
            {...props}
            ref={inputRef}
            inputMode="decimal"
            autoComplete="off"
            className={INPUT}
            value={value}
            onFocus={(event) => {
              event.target.select()
            }}
            onChange={(event) => {
              onChange(event.target.value)
            }}
          />
          {beside}
        </div>
      )}
    </FormField>
  )
}
