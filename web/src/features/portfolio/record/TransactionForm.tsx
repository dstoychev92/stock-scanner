import { type ReactNode, useEffect, useRef, useState } from "react"

import type { Meta, Strategy, TransactionValues } from "@/api/types"
import { Choice } from "@/components/Choice"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"

import { FormField } from "./FormField"
import { NumberField } from "./NumberField"
import { readNumber } from "./readNumber"
import { INPUT } from "./styles"

const QUANTITIES = [
  { id: "shares", name: "Shares" },
  { id: "amount", name: "Amount in USD" },
] as const
type Quantity = (typeof QUANTITIES)[number]["id"]

const NO_STRATEGY = "none"

/** What the fields start with, as text. */
export interface InitialValues {
  date: string
  price: string
  shares: string
  fees: string
  note: string
}

interface TransactionFormProps {
  meta: Meta
  initial: InitialValues
  priceHint?: ReactNode
  sharesHint?: ReactNode
  /** The strategy that is suggested for a purchase; undefined where none can be chosen. */
  suggested?: Strategy | null
  /** Below the fields. */
  notes: string[]
  submitName: string
  isPending: boolean
  /** Why the last try was refused. */
  refusal: Error | null
  onSubmit: (values: TransactionValues, strategy: Strategy | null) => void
  onCancel: () => void
}

/**
 * The fields of a purchase or a sale. It only finds out whether numbers were typed; what they mean
 * and whether they are allowed is decided by the API.
 */
export function TransactionForm({
  meta,
  initial,
  priceHint,
  sharesHint,
  suggested,
  notes,
  submitName,
  isPending,
  refusal,
  onSubmit,
  onCancel,
}: TransactionFormProps) {
  const [fields, setFields] = useState({ ...initial, amount: "" })
  const [quantity, setQuantity] = useState<Quantity>("shares")
  const [strategy, setStrategy] = useState<Strategy | null>(suggested ?? null)
  const [tries, setTries] = useState(0)
  const isChecked = tries > 0
  const form = useRef<HTMLFormElement>(null)
  const priceInput = useRef<HTMLInputElement>(null)
  useEffect(() => {
    // The price is what differs most often from what is filled in.
    priceInput.current?.focus()
  }, [])
  const change = (name: keyof typeof fields) => (value: string) => {
    setFields((current) => ({ ...current, [name]: value }))
  }

  const submit = () => {
    setTries((count) => count + 1)
    const price = readNumber(fields.price)
    const count = readNumber(fields[quantity])
    const fees = fields.fees.trim() === "" ? "0" : readNumber(fields.fees)
    if (
      fields.date === "" ||
      price === null ||
      count === null ||
      fees === null
    ) {
      return
    }
    onSubmit(
      { date: fields.date, price, [quantity]: count, fees, note: fields.note },
      strategy
    )
  }
  useEffect(() => {
    if (tries === 0) return
    form.current
      ?.querySelector<HTMLInputElement>("[aria-invalid=true]")
      ?.focus()
  }, [tries])

  return (
    <form
      ref={form}
      noValidate
      className="flex flex-col gap-2.5"
      onSubmit={(event) => {
        event.preventDefault()
        if (!isPending) submit()
      }}
    >
      <FormField
        label="Date"
        problem={
          isChecked && fields.date === "" ? "Choose a whole date." : undefined
        }
      >
        {(props) => (
          <Input
            {...props}
            type="date"
            className={INPUT}
            value={fields.date}
            onChange={(event) => {
              change("date")(event.target.value)
            }}
          />
        )}
      </FormField>
      <NumberField
        label="Price per share, USD"
        value={fields.price}
        onChange={change("price")}
        isChecked={isChecked}
        hint={priceHint}
        inputRef={priceInput}
      />
      <NumberField
        // The two keep what was typed into them.
        key={quantity}
        label={quantity === "shares" ? "Number of shares" : "Amount in USD"}
        value={fields[quantity]}
        onChange={change(quantity)}
        isChecked={isChecked}
        hint={
          quantity === "shares" ? (
            sharesHint
          ) : (
            <p>Without the fees. It is turned into shares when it is saved.</p>
          )
        }
        beside={
          <Choice
            label="How many"
            options={[...QUANTITIES]}
            value={quantity}
            onChange={setQuantity}
          />
        }
      />
      <NumberField
        label="Fees, USD"
        value={fields.fees}
        onChange={change("fees")}
        isChecked={isChecked}
        isOptional
      />
      <FormField label="Note">
        {(props) => (
          <Input
            {...props}
            autoComplete="off"
            className={INPUT}
            value={fields.note}
            onChange={(event) => {
              change("note")(event.target.value)
            }}
          />
        )}
      </FormField>
      {suggested !== undefined && (
        <StrategyChoice
          meta={meta}
          value={strategy}
          suggested={suggested}
          onChange={setStrategy}
        />
      )}
      <ul className="border-t pt-2 text-xs text-muted-foreground">
        {notes.map((note) => (
          <li key={note}>{note}</li>
        ))}
      </ul>
      {refusal && (
        <p role="alert" className="border-l-4 border-destructive py-0.5 pl-3">
          {refusal.message}
        </p>
      )}
      <div className="flex justify-end gap-2">
        <Button size="sm" variant="outline" onClick={onCancel} type="button">
          Cancel
        </Button>
        <Button size="sm" type="submit" disabled={isPending}>
          {submitName}
        </Button>
      </div>
    </form>
  )
}

interface StrategyChoiceProps {
  meta: Meta
  value: Strategy | null
  suggested: Strategy | null
  onChange: (strategy: Strategy | null) => void
}

/** The strategy that a purchase follows, if any. */
function StrategyChoice({
  meta,
  value,
  suggested,
  onChange,
}: StrategyChoiceProps) {
  const best = meta.strategies.find(({ id }) => id === suggested)
  return (
    <div className="flex flex-col gap-1">
      <p className="text-muted-foreground">Strategy this purchase follows</p>
      <Choice
        label="Strategy this purchase follows"
        options={[{ id: NO_STRATEGY, name: "None" }, ...meta.strategies]}
        value={value ?? NO_STRATEGY}
        onChange={(id) => {
          onChange(id === NO_STRATEGY ? null : id)
        }}
      />
      <p className="text-xs text-muted-foreground">
        {best
          ? `Fits best in the newest scan: ${best.name}.`
          : `In the newest scan: ${meta.best_strategy.none}.`}{" "}
        {value !== null && meta.portfolio.strategy_note}
      </p>
    </div>
  )
}
