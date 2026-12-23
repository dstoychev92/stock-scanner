import { Dialog } from "radix-ui"
import { type ReactNode, useEffect } from "react"

import { cn } from "@/lib/utils"

/** The width beside the table: 560 px, less in a window narrower than the app is made for. */
const WIDTH = "w-140 max-w-2/5"

interface DetailsPanelProps {
  /** Names the panel for screen readers. */
  title: string
  /** Beside the table if there is room, else over the whole window. */
  coversTable: boolean
  onClose: () => void
  /** Called once a covering panel is gone, to put the focus back in the table. */
  onClosed: () => void
  children: ReactNode
}

/** The frame of the stock details. Escape closes it. */
export function DetailsPanel({
  title,
  coversTable,
  onClose,
  onClosed,
  children,
}: DetailsPanelProps) {
  useEffect(() => {
    if (coversTable) return // The dialog listens itself.
    const onKeyDown = (event: KeyboardEvent) => {
      // Handled already if it closed a menu or a tooltip or cleared the search.
      if (event.key === "Escape" && !event.defaultPrevented) onClose()
    }
    document.addEventListener("keydown", onKeyDown)
    return () => {
      document.removeEventListener("keydown", onKeyDown)
    }
  }, [coversTable, onClose])

  if (!coversTable) {
    return (
      <aside
        aria-label={title}
        className={cn(WIDTH, "shrink-0 overflow-hidden border")}
      >
        {children}
      </aside>
    )
  }
  return (
    <Dialog.Root
      open
      onOpenChange={(open) => {
        if (!open) onClose()
      }}
    >
      <Dialog.Portal>
        <Dialog.Content
          aria-describedby={undefined}
          className="fixed inset-0 z-40 bg-background outline-none"
          onCloseAutoFocus={(event) => {
            event.preventDefault()
            onClosed()
          }}
        >
          <Dialog.Title className="sr-only">{title}</Dialog.Title>
          {children}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
