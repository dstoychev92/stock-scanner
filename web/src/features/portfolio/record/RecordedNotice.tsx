import { X } from "lucide-react"
import { useContext } from "react"
import { Link } from "react-router"

import { usePortfolio } from "@/api/queries"
import { positionPath } from "@/app/sections"
import { Button } from "@/components/ui/button"

import { findPosition } from "../findPosition"
import { type Recorded, RecordedContext } from "./recordContext"

/** Says at the foot of every page what was just recorded, with a link to its position. */
export function RecordedNotice() {
  const { recorded, onDismiss } = useContext(RecordedContext)
  return (
    // Always there, so that screen readers notice what appears in it.
    <div role="status" aria-label="Recorded">
      {recorded && (
        <div className="flex items-center gap-3 border-t bg-muted px-4 py-1">
          <p className="font-medium">{recorded.text}</p>
          {recorded.purchaseId !== null && (
            <PositionLink
              purchaseId={recorded.purchaseId}
              onFollow={onDismiss}
            />
          )}
          <Button
            size="icon-xs"
            variant="ghost"
            aria-label="Dismiss"
            className="ml-auto"
            onClick={onDismiss}
          >
            <X aria-hidden />
          </Button>
        </div>
      )}
    </div>
  )
}

/** Appears once the portfolio is loaded again. */
function PositionLink({
  purchaseId,
  onFollow,
}: {
  purchaseId: NonNullable<Recorded["purchaseId"]>
  onFollow: () => void
}) {
  const { data } = usePortfolio()
  const position = findPosition(data, [purchaseId])
  if (!position) return null
  return (
    <Link
      to={positionPath(position.id)}
      className="underline underline-offset-2"
      onClick={onFollow}
    >
      Open the position
    </Link>
  )
}
