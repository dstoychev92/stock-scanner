import type { Meta } from "@/api/types"
import { useUrlView } from "@/lib/useUrlView"

import { type ScannerView, viewFromUrl, viewToUrl } from "./view"

/** The view of the scanner page, kept in step with the URL. */
export function useScannerView(meta: Meta) {
  return useUrlView<ScannerView>(
    (params) => viewFromUrl(params, meta),
    (view) => viewToUrl(view, meta)
  )
}
