import type { LearningDecision } from "@/api/queries"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
} from "@/components/ui/dialog"

export interface Question {
  title: string
  /** What it is about, where the text does not say that. */
  about?: string
  /** What will change, in the words of the API. */
  text: string
  /** The name of the button that does it. */
  action: string
  decision: LearningDecision
}

interface ConfirmDialogProps {
  question: Question
  isBusy: boolean
  onConfirm: () => void
  onCancel: () => void
  onCloseAutoFocus: (event: Event) => void
}

/** Asks once before something changes what is in effect. */
export function ConfirmDialog({
  question,
  isBusy,
  onConfirm,
  onCancel,
  onCloseAutoFocus,
}: ConfirmDialogProps) {
  return (
    <Dialog
      open
      onOpenChange={(isOpen) => {
        if (!isOpen) onCancel()
      }}
    >
      <DialogContent
        role="alertdialog"
        onCloseAutoFocus={onCloseAutoFocus}
        onInteractOutside={(event) => {
          event.preventDefault()
        }}
      >
        <DialogTitle>{question.title}</DialogTitle>
        <DialogDescription asChild>
          <div className="flex flex-col gap-1">
            {question.about !== undefined && (
              <p className="font-medium text-foreground">{question.about}</p>
            )}
            <p>{question.text}</p>
          </div>
        </DialogDescription>
        <div className="flex justify-end gap-2">
          <Button size="sm" variant="outline" onClick={onCancel}>
            Cancel
          </Button>
          <Button size="sm" disabled={isBusy} onClick={onConfirm}>
            {question.action}
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  )
}
