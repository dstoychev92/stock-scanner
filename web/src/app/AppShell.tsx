import { Outlet } from "react-router"

import { useMeta } from "@/api/queries"

import { AppHeader } from "./AppHeader"

/** What surrounds every page. */
export function AppShell() {
  const meta = useMeta()
  return (
    <div className="flex min-h-dvh flex-col">
      <AppHeader />
      <main className="flex-1 px-4 py-3">
        <Outlet />
      </main>
      <footer className="border-t px-4 py-1.5 text-xs text-muted-foreground">
        {meta.data?.disclaimer}
      </footer>
    </div>
  )
}
