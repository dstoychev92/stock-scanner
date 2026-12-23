import { useRunScanError, useScanStatus } from "@/api/queries"

/** Tells what went wrong with the last run of the pipeline; nothing if all is well. */
export function ScanNotice() {
  const status = useScanStatus()
  const startError = useRunScanError()
  const job = status.data

  let problem: string | null = null
  if (job?.state === "running") {
    if (status.isError) {
      problem = "Lost contact with the app's server while a scan was running."
    }
  } else if (startError) {
    problem = `The scan could not start. ${startError.message}`
  } else if (job?.state === "failed") {
    problem = `The last scan failed: ${job.error ?? "no reason given"}`
  }

  if (problem !== null) {
    return (
      <p role="alert" className="border-b px-4 py-1.5 text-destructive">
        {problem}
      </p>
    )
  }
  if (job?.warning) {
    return (
      <p role="status" className="border-b px-4 py-1.5">
        {job.warning}
      </p>
    )
  }
  return null
}
