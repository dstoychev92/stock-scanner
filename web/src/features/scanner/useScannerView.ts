import { useCallback, useEffect, useState } from "react"
import {
  NavigationType,
  useLocation,
  useNavigationType,
  useSearchParams,
} from "react-router"

import type { Meta } from "@/api/types"
import { useSettledValue } from "@/lib/useSettledValue"

import { type ScannerView, viewFromUrl, viewToUrl } from "./view"

// Browsers refuse to change the address many times a second, as holding down an arrow
// key would do.
const URL_DELAY_MS = 200

/**
 * The view of the scanner page. It starts from the URL and is written back to it shortly
 * after each change, so that a reload or a copied link shows the same.
 */
export function useScannerView(
  meta: Meta
): [ScannerView, (change: Partial<ScannerView>) => void] {
  const [params, setParams] = useSearchParams()
  const { key } = useLocation()
  const navigationType = useNavigationType()
  const [view, setView] = useState(() => viewFromUrl(params, meta))

  // This hook only replaces the address. Anything else is a followed link or the back
  // button, and the view follows it.
  const [seenKey, setSeenKey] = useState(key)
  if (key !== seenKey) {
    setSeenKey(key)
    if (navigationType !== NavigationType.Replace) {
      setView(viewFromUrl(params, meta))
    }
  }

  const settled = useSettledValue(view, URL_DELAY_MS)
  useEffect(() => {
    // Only a change of the view writes; `params` may be newer than `settled`.
    setParams(viewToUrl(settled, meta), { replace: true })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settled])

  const update = useCallback((change: Partial<ScannerView>) => {
    setView((current) => ({ ...current, ...change }))
  }, [])
  return [view, update]
}
