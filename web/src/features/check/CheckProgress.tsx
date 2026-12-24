import { LoaderCircle } from "lucide-react"

/** What a running check of a stock does, and how long it takes. */
export function CheckProgress({ ticker }: { ticker: string }) {
  return (
    <>
      <LoaderCircle
        aria-hidden
        className="mr-1.5 inline size-3.5 animate-spin align-[-2px]"
      />
      Checking {ticker}: downloading prices and news, rating the stock, writing
      the check. This takes about ten seconds, longer with an AI model.
    </>
  )
}
