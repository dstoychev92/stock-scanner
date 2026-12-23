import { useCompanyStatus, useRunScanError, useScanStatus } from "@/api/queries"

/**
 * Tells what went wrong with the last run of the pipeline, what it wrote and what that cost,
 * and which company figures are missing; nothing if there is nothing to tell.
 */
export function ScanNotice() {
  const status = useScanStatus()
  const company = useCompanyStatus()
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
  const notices = [
    job?.warning,
    ...(job?.notices ?? []),
    job?.explanations,
  ].filter((notice) => notice != null)
  // What the last run has to say goes first: it also tells why figures are missing.
  // While the state of the figures is asked for again, the known one is out of date.
  const isIdle = job && job.state !== "running" && !company.isFetching
  if (isIdle && !job.notices.length && company.data?.notice) {
    notices.push(company.data.notice)
  }
  if (notices.length === 0) return null
  return (
    <div role="status" className="border-b px-4 py-1.5">
      {notices.map((notice) => (
        <p key={notice}>{notice}</p>
      ))}
    </div>
  )
}
