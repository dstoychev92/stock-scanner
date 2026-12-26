import type { Movement, Transaction } from "@/api/types"
import { Button } from "@/components/ui/button"
import { formatAllShares, formatPrice, formatTypedPrice } from "@/lib/format"
import { cn } from "@/lib/utils"

import { CELL, HEADING, NUMBER } from "./cells"
import { DateText } from "./DateText"
import { Gain } from "./Gain"
import { KIND_NAMES } from "./record/kindNames"
import { useRecord } from "./record/recordContext"

/** What a transaction did to its position; unknown while the records do not add up. */
type Effect = Pick<Movement, "shares_after" | "average_cost" | "realised">

interface TransactionTableProps {
  label: string
  transactions: { transaction: Transaction; effect?: Effect }[]
}

/** Transactions as they were typed, with the buttons that correct and delete them. */
export function TransactionTable({
  label,
  transactions,
}: TransactionTableProps) {
  const record = useRecord()
  const hasEffects = transactions.some(({ effect }) => effect !== undefined)
  const isAdjusted = transactions.some(({ transaction }) =>
    differsToday(transaction)
  )
  const number = cn(HEADING, "text-right")
  const text = cn(HEADING, "text-left")
  return (
    <div className="relative max-w-full overflow-x-auto border-t">
      <table aria-label={label} className="border-separate border-spacing-0">
        <thead>
          <tr>
            <th scope="col" className={text}>
              Date
            </th>
            <th scope="col" className={text}>
              Kind
            </th>
            <th scope="col" className={number}>
              Shares
            </th>
            <th scope="col" className={number}>
              Price
            </th>
            <th scope="col" className={number}>
              Fees
            </th>
            <th scope="col" className={number}>
              Paid or received
            </th>
            {isAdjusted && (
              <th scope="col" className={number}>
                In today&apos;s shares
              </th>
            )}
            {hasEffects && (
              <>
                <th scope="col" className={number}>
                  Realised
                </th>
                <th scope="col" className={number}>
                  Shares after it
                </th>
                <th scope="col" className={number}>
                  Average cost after it
                </th>
              </>
            )}
            <th scope="col" className={text}>
              Note
            </th>
            <th scope="col" className={HEADING}>
              <span className="sr-only">Change</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {transactions.map(({ transaction, effect }) => {
            const { id, date, kind } = transaction
            const name = `the ${KIND_NAMES[kind]} of ${date}`
            return (
              <tr key={id}>
                <td className={CELL}>
                  <DateText date={date} />
                </td>
                <td className={cn(CELL, "first-letter:uppercase")}>
                  {KIND_NAMES[kind]}
                </td>
                <td className={cn(CELL, NUMBER)}>
                  {formatAllShares(transaction.shares)}
                </td>
                <td className={cn(CELL, NUMBER)}>
                  {formatTypedPrice(transaction.price)}
                </td>
                <td className={cn(CELL, NUMBER)}>
                  {formatPrice(transaction.fees)}
                </td>
                <td className={cn(CELL, NUMBER)}>
                  {formatPrice(transaction.money)}
                </td>
                {isAdjusted && (
                  <td className={cn(CELL, NUMBER, "whitespace-nowrap")}>
                    {differsToday(transaction) &&
                      `${formatAllShares(transaction.split_adjusted_shares)} at ${formatPrice(transaction.split_adjusted_price)}`}
                  </td>
                )}
                {hasEffects && (
                  <>
                    <td className={cn(CELL, NUMBER)}>
                      {effect && effect.realised !== null && (
                        <Gain value={effect.realised} />
                      )}
                    </td>
                    <td className={cn(CELL, NUMBER)}>
                      {effect && formatAllShares(effect.shares_after)}
                    </td>
                    <td className={cn(CELL, NUMBER)}>
                      {effect && formatPrice(effect.average_cost)}
                    </td>
                  </>
                )}
                <td className={cn(CELL, "max-w-80 break-words")}>
                  {transaction.note}
                </td>
                <td className={cn(CELL, "whitespace-nowrap")}>
                  <span className="flex gap-1">
                    <Button
                      size="xs"
                      variant="outline"
                      aria-label={`Edit ${name}`}
                      onClick={() => {
                        record({ kind: "edit", transaction })
                      }}
                    >
                      Edit
                    </Button>
                    <Button
                      size="xs"
                      variant="ghost"
                      aria-label={`Delete ${name}`}
                      onClick={() => {
                        record({ kind: "delete", transaction })
                      }}
                    >
                      Delete
                    </Button>
                  </span>
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

/** Whether splits have changed the shares and the price since. */
function differsToday(transaction: Transaction): boolean {
  return transaction.split_adjusted_shares !== transaction.shares
}
