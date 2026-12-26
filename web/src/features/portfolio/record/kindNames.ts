import type { TransactionKind } from "@/api/types"

/** The kinds of a transaction in a sentence. */
export const KIND_NAMES: Record<TransactionKind, string> = {
  buy: "purchase",
  sell: "sale",
}
