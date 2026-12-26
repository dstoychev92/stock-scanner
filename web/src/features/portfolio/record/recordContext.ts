import { createContext, useContext } from "react"

import type { Position, Transaction } from "@/api/types"

/** What a dialog is opened for. */
export type RecordTask =
  | { kind: "buy"; ticker: string }
  | { kind: "sell"; position: Pick<Position, "id" | "ticker"> }
  | { kind: "edit"; transaction: Transaction }
  | { kind: "delete"; transaction: Transaction }

/** What was just stored. */
export interface Recorded {
  /** Without shares and amounts: it stays on the screen. */
  text: string
  /** A purchase of the position that it belongs to; null if there is nothing to lead to. */
  purchaseId: number | null
}

/** Opens the dialog for a purchase, a sale or a change of the records. */
export const RecordContext = createContext<(task: RecordTask) => void>(
  () => undefined
)

export const RecordedContext = createContext<{
  recorded: Recorded | null
  onDismiss: () => void
}>({ recorded: null, onDismiss: () => undefined })

export function useRecord(): (task: RecordTask) => void {
  return useContext(RecordContext)
}
