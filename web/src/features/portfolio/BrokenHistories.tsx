import type { BrokenHistory } from "@/api/types"

import { SplitList } from "./SplitList"
import { TransactionTable } from "./TransactionTable"

/** Stocks whose records do not add up, with everything that can be corrected. */
export function BrokenHistories({ broken }: { broken: BrokenHistory[] }) {
  return broken.map(({ ticker, problem, transactions, splits }) => (
    <section
      key={ticker}
      aria-label={`Records of ${ticker} to correct`}
      className="flex flex-col items-start gap-2 border-l-4 border-destructive py-0.5 pl-3"
    >
      <p className="font-medium">{problem}</p>
      <TransactionTable
        label={`Transactions of ${ticker}`}
        transactions={transactions.map((transaction) => ({ transaction }))}
      />
      {splits.length > 0 && <SplitList ticker={ticker} splits={splits} />}
    </section>
  ))
}
