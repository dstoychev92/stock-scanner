import type { ReactNode } from "react"

/** Why there is nothing to show, in the words of the API. */
export function Reason({ children }: { children: ReactNode }) {
  return <p className="border-l-4 py-0.5 pl-3">{children}</p>
}
