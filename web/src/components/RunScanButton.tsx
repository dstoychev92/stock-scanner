import { Play } from "lucide-react"

import { useRunScan, useScanStatus } from "@/api/queries"
import { Button } from "@/components/ui/button"

/** Starts the daily pipeline. Its progress and problems are shown in the header. */
export function RunScanButton() {
  const status = useScanStatus()
  const run = useRunScan()
  const running = status.data?.state === "running"
  return (
    <Button
      size="sm"
      variant="outline"
      disabled={running || run.isPending}
      onClick={() => {
        run.mutate()
      }}
    >
      <Play aria-hidden />
      {running ? "Scan running" : "Run scan"}
    </Button>
  )
}
