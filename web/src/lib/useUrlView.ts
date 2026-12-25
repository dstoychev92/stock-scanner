import { useCallback, useEffect, useState } from "react"
import {
  NavigationType,
  useLocation,
  useNavigationType,
  useSearchParams,
} from "react-router"

import { useSettledValue } from "@/lib/useSettledValue"

// Browsers refuse to change the address many times a second, as holding down an arrow
// key would do.
const URL_DELAY_MS = 200

/**
 * The view of a page. It starts from the URL and is written back to it shortly after each
 * change, so that a reload or a copied link shows the same. The third function makes a change that
 * the back button takes back.
 */
export function useUrlView<T extends object>(
  fromUrl: (params: URLSearchParams) => T,
  toUrl: (view: T) => URLSearchParams
): [T, (change: Partial<T>) => void, (change: Partial<T>) => void] {
  const [params, setParams] = useSearchParams()
  const { key } = useLocation()
  const navigationType = useNavigationType()
  const [view, setView] = useState(() => fromUrl(params))

  // This hook only replaces the address. Anything else is a followed link or the back
  // button, and the view follows it.
  const [seenKey, setSeenKey] = useState(key)
  if (key !== seenKey) {
    setSeenKey(key)
    if (navigationType !== NavigationType.Replace) {
      setView(fromUrl(params))
    }
  }

  const settled = useSettledValue(view, URL_DELAY_MS)
  useEffect(() => {
    // Only a change of the view writes; `params` may be newer than `settled`.
    setParams(toUrl(settled), { replace: true })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settled])

  const update = useCallback((change: Partial<T>) => {
    setView((current) => ({ ...current, ...change }))
  }, [])
  const open = (change: Partial<T>) => {
    // First the address to come back to, which may be a moment behind.
    setParams(toUrl(view), { replace: true })
    const next = { ...view, ...change }
    setView(next)
    setParams(toUrl(next))
  }
  return [view, update, open]
}
