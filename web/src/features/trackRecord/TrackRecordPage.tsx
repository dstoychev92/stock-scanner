import { useTrackRecord } from "@/api/queries"
import { LoadState } from "@/components/LoadState"

import { TrackRecordSections } from "./TrackRecordSections"

/** How good the logged outlooks were, and whether the AI model adds to the base rate. */
export function TrackRecordPage() {
  const { data: record, error } = useTrackRecord()
  if (record) return <TrackRecordSections record={record} />
  return (
    <LoadState
      error={error}
      loadingTitle="Loading the track record"
      failedTitle="The track record could not be loaded"
    />
  )
}
