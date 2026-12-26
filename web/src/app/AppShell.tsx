import { Outlet } from "react-router"

import { useMeta } from "@/api/queries"

import { TooltipProvider } from "@/components/ui/tooltip"

import { RecordedNotice } from "@/features/portfolio/record/RecordedNotice"
import { RecordProvider } from "@/features/portfolio/record/RecordProvider"

import { AppHeader } from "./AppHeader"

const TOOLTIP_DELAY_MS = 300

/** What surrounds every page. The page scrolls between the header and the footer. */
export function AppShell() {
  const meta = useMeta()
  return (
    <TooltipProvider delayDuration={TOOLTIP_DELAY_MS}>
      <RecordProvider>
        <div className="flex h-dvh flex-col">
          <AppHeader />
          <main className="min-h-0 flex-1 overflow-y-auto px-4 py-3">
            <Outlet />
          </main>
          <RecordedNotice />
          <footer className="border-t px-4 py-1.5 text-xs text-muted-foreground">
            {meta.data?.disclaimer}
          </footer>
        </div>
      </RecordProvider>
    </TooltipProvider>
  )
}
