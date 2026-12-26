import {
  useAddTransaction,
  useChangeTransaction,
  useMeta,
  usePortfolioPrefill,
} from "@/api/queries"
import type { Meta, PortfolioPrefill, Transaction } from "@/api/types"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog"
import { formatAllShares, formatDate, formatForField } from "@/lib/format"

import { KIND_NAMES } from "./kindNames"
import type { Recorded, RecordTask } from "./recordContext"
import { type InitialValues, TransactionForm } from "./TransactionForm"

export interface RecordDialogProps {
  onClose: () => void
  /** Called with what to say once it is stored. */
  onDone: (recorded: Recorded) => void
  onCloseAutoFocus: (event: Event) => void
}

type FormTask = Exclude<RecordTask, { kind: "delete" }>

/** The dialog that records a purchase or a sale, or corrects one. */
export function TransactionDialog({
  task,
  onClose,
  onDone,
  onCloseAutoFocus,
}: RecordDialogProps & { task: FormTask }) {
  const meta = useMeta().data
  const title =
    task.kind === "buy"
      ? `Record a purchase of ${task.ticker}`
      : task.kind === "sell"
        ? `Record a sale of ${task.position.ticker}`
        : `Edit the ${KIND_NAMES[task.transaction.kind]} of ${task.transaction.ticker}`
  return (
    <Dialog
      open
      onOpenChange={(isOpen) => {
        if (!isOpen) onClose()
      }}
    >
      <DialogContent
        aria-describedby={undefined}
        onCloseAutoFocus={onCloseAutoFocus}
        // A click beside it must not lose what was typed. Escape and "Cancel" close it.
        onInteractOutside={(event) => {
          event.preventDefault()
        }}
      >
        <DialogTitle>{title}</DialogTitle>
        {!meta ? (
          <p>Loading the form…</p>
        ) : task.kind === "edit" ? (
          <EditForm
            transaction={task.transaction}
            meta={meta}
            onClose={onClose}
            onDone={onDone}
          />
        ) : (
          <NewForm task={task} meta={meta} onClose={onClose} onDone={onDone} />
        )}
      </DialogContent>
    </Dialog>
  )
}

type FormProps = Omit<RecordDialogProps, "onCloseAutoFocus"> & { meta: Meta }

/** A purchase or a sale, once it is known what the form starts with. */
function NewForm({
  task,
  meta,
  onClose,
  onDone,
}: FormProps & { task: Exclude<FormTask, { kind: "edit" }> }) {
  const isSale = task.kind === "sell"
  const ticker = isSale ? task.position.ticker : task.ticker
  const { data: prefill, error } = usePortfolioPrefill(ticker)
  const add = useAddTransaction()
  if (!prefill) {
    return error ? (
      <>
        <p role="alert">{error.message}</p>
        <Button
          size="sm"
          variant="outline"
          className="self-end"
          onClick={onClose}
        >
          Close
        </Button>
      </>
    ) : (
      <p>Loading the form…</p>
    )
  }
  return (
    <TransactionForm
      meta={meta}
      initial={initialValues(prefill, isSale)}
      priceHint={<PriceHint prefill={prefill} isSale={isSale} />}
      sharesHint={isSale && <SharesHint held={prefill.shares_held} />}
      suggested={isSale ? undefined : prefill.best_strategy}
      notes={[meta.portfolio.record_note]}
      submitName={isSale ? "Record sale" : "Record purchase"}
      isPending={add.isPending}
      refusal={add.error}
      onSubmit={(values, strategy) => {
        add.mutate(
          {
            ...values,
            ticker: prefill.ticker,
            kind: task.kind,
            ...(isSale ? {} : { strategy }),
          },
          {
            onSuccess: ({ transaction }) => {
              onDone({
                text: `The ${KIND_NAMES[transaction.kind]} of ${transaction.ticker} is recorded.`,
                purchaseId: isSale ? task.position.id : transaction.id,
              })
            },
          }
        )
      }}
      onCancel={onClose}
    />
  )
}

function EditForm({
  transaction,
  meta,
  onClose,
  onDone,
}: FormProps & { transaction: Transaction }) {
  const { id, ticker, kind } = transaction
  const change = useChangeTransaction()
  return (
    <TransactionForm
      meta={meta}
      initial={{
        date: transaction.date,
        price: formatForField(transaction.price),
        shares: formatForField(transaction.shares),
        fees: formatForField(transaction.fees),
        note: transaction.note,
      }}
      notes={[meta.portfolio.edit_note, meta.portfolio.record_note]}
      submitName="Save changes"
      isPending={change.isPending}
      refusal={change.error}
      onSubmit={(values) => {
        change.mutate(
          { id, values },
          {
            onSuccess: () => {
              onDone({
                text: `The ${KIND_NAMES[kind]} of ${ticker} is changed.`,
                purchaseId: null,
              })
            },
          }
        )
      }}
      onCancel={onClose}
    />
  )
}

function initialValues(
  { today, price, shares_held: held }: PortfolioPrefill,
  isSale: boolean
): InitialValues {
  return {
    date: today,
    price: price === null ? "" : formatForField(price),
    shares: isSale && held ? formatForField(held) : "",
    fees: "0",
    note: "",
  }
}

/** Of which day the filled-in price is. */
function PriceHint({
  prefill: { price_date: date },
  isSale,
}: {
  prefill: PortfolioPrefill
  isSale: boolean
}) {
  if (date === null) return <p>No price of this stock is cached.</p>
  return (
    <p>
      Filled in: the close of <time dateTime={date}>{formatDate(date)}</time>,
      the newest cached one. Change it to the price that you{" "}
      {isSale ? "got" : "paid"}.
    </p>
  )
}

function SharesHint({ held }: { held: number | null }) {
  if (held === null) return null
  return <p>You hold {formatAllShares(held)}. For a part of them, type less.</p>
}
