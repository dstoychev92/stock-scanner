import { useState } from "react"

import { useMediaQuery } from "@/lib/useMediaQuery"

/** Where the browser keeps the user's choice. */
export const SIDEBAR_KEY = "stock-scanner.sidebar"

/** Windows with room for the names of the sections, as long as the user has not chosen. */
export const ROOM_FOR_NAMES = "(min-width: 1600px)"

type Choice = "expanded" | "collapsed"

/** Whether the sidebar shows only icons, and how to change that. The choice is remembered. */
export function useSidebar() {
  const hasRoom = useMediaQuery(ROOM_FOR_NAMES)
  const [choice, setChoice] = useState(storedChoice)
  const isCollapsed = choice === null ? !hasRoom : choice === "collapsed"
  const toggle = () => {
    const next: Choice = isCollapsed ? "expanded" : "collapsed"
    setChoice(next)
    store(next)
  }
  return { isCollapsed, toggle }
}

/** The stored choice, or null if there is none that can be read. */
function storedChoice(): Choice | null {
  try {
    const stored = window.localStorage.getItem(SIDEBAR_KEY)
    return stored === "expanded" || stored === "collapsed" ? stored : null
  } catch {
    // The browser can refuse access. Then the width of the window decides.
    return null
  }
}

function store(choice: Choice) {
  try {
    window.localStorage.setItem(SIDEBAR_KEY, choice)
  } catch {
    // Without storage the choice lasts until the page is loaded again.
  }
}
