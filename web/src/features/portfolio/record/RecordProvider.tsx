import { type ReactNode, useCallback, useMemo, useRef, useState } from "react"

import { useIsPortfolioChanging } from "@/api/queries"

import { DeleteDialog } from "./DeleteDialog"
import {
  RecordContext,
  type Recorded,
  RecordedContext,
  type RecordTask,
} from "./recordContext"
import { TransactionDialog } from "./TransactionDialog"

/** Shows the dialogs that record, change and delete purchases and sales, on every page. */
export function RecordProvider({ children }: { children: ReactNode }) {
  const [task, setTask] = useState<RecordTask | null>(null)
  const [recorded, setRecorded] = useState<Recorded | null>(null)
  const opener = useRef<Element | null>(null)

  const open = useCallback((next: RecordTask) => {
    opener.current = document.activeElement
    setRecorded(null)
    setTask(next)
  }, [])
  const isSaving = useIsPortfolioChanging()
  const close = () => {
    // Its outcome would be lost.
    if (!isSaving) setTask(null)
  }
  const dialog = {
    onClose: close,
    onDone: (done: Recorded) => {
      setTask(null)
      setRecorded(done)
    },
    // There is no trigger that the dialog knows of.
    onCloseAutoFocus: (event: Event) => {
      event.preventDefault()
      if (opener.current instanceof HTMLElement) opener.current.focus()
    },
  }
  const notice = useMemo(
    () => ({
      recorded,
      onDismiss: () => {
        setRecorded(null)
      },
    }),
    [recorded]
  )
  return (
    <RecordContext value={open}>
      <RecordedContext value={notice}>
        {children}
        {task?.kind === "delete" && (
          <DeleteDialog transaction={task.transaction} {...dialog} />
        )}
        {task && task.kind !== "delete" && (
          <TransactionDialog task={task} {...dialog} />
        )}
      </RecordedContext>
    </RecordContext>
  )
}
