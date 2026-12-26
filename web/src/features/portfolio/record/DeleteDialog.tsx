import { useDeleteTransaction, useMeta } from "@/api/queries"
import type { Transaction } from "@/api/types"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
} from "@/components/ui/dialog"
import { formatAllShares, formatDate, formatTypedPrice } from "@/lib/format"

import { KIND_NAMES } from "./kindNames"
import type { RecordDialogProps } from "./TransactionDialog"

/** Asks before a recorded transaction is deleted, which cannot be undone. */
export function DeleteDialog({
  transaction,
  onClose,
  onDone,
  onCloseAutoFocus,
}: RecordDialogProps & { transaction: Transaction }) {
  const { id, ticker, kind, date, shares, price } = transaction
  const meta = useMeta().data
  const remove = useDeleteTransaction()
  return (
    <Dialog
      open
      onOpenChange={(isOpen) => {
        if (!isOpen) onClose()
      }}
    >
      <DialogContent
        role="alertdialog"
        onCloseAutoFocus={onCloseAutoFocus}
        onInteractOutside={(event) => {
          event.preventDefault()
        }}
      >
        <DialogTitle>Delete this {KIND_NAMES[kind]}?</DialogTitle>
        <DialogDescription asChild>
          <div className="flex flex-col gap-1">
            <p className="font-medium text-foreground tabular-nums">
              {ticker}, {KIND_NAMES[kind]} of {formatDate(date)}:{" "}
              {formatAllShares(shares)} shares at {formatTypedPrice(price)} USD
            </p>
            <p>{meta?.portfolio.delete_note}</p>
          </div>
        </DialogDescription>
        {remove.error && (
          <p role="alert" className="border-l-4 border-destructive py-0.5 pl-3">
            {remove.error.message}
          </p>
        )}
        <div className="flex justify-end gap-2">
          <Button size="sm" variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button
            size="sm"
            variant="destructive"
            disabled={remove.isPending}
            onClick={() => {
              remove.mutate(id, {
                onSuccess: () => {
                  onDone({
                    text: `The ${KIND_NAMES[kind]} of ${ticker} is deleted.`,
                    purchaseId: null,
                  })
                },
              })
            }}
          >
            Delete
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  )
}
