import { Button } from "@/components/ui/button"

import { useRecord } from "./recordContext"

/** Opens the form that records a purchase of a stock. */
export function BuyButton({ ticker }: { ticker: string }) {
  const record = useRecord()
  return (
    <Button
      size="sm"
      variant="outline"
      aria-label={`Buy: record a purchase of ${ticker}`}
      title="Record a purchase"
      onClick={() => {
        record({ kind: "buy", ticker })
      }}
    >
      Buy
    </Button>
  )
}
