import { useCallback } from "react"
import { useLocation, useNavigate } from "react-router"

import { useRunCheck } from "@/api/queries"
import { checkPath } from "@/app/sections"

/**
 * Checks a stock and opens the page about it. The click itself sends the request, not the page
 * that it leads to, so that a reload or the back button cannot repeat it.
 */
export function useStartCheck(): (ticker: string) => void {
  const { mutate } = useRunCheck()
  const navigate = useNavigate()
  const { pathname } = useLocation()
  return useCallback(
    (ticker) => {
      mutate({ ticker, refresh: false })
      const path = checkPath(ticker)
      if (path !== pathname) void navigate(path)
    },
    [mutate, navigate, pathname]
  )
}
