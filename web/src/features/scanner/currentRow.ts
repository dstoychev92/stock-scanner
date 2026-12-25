import { createContext } from "react"

/**
 * Tells the cells of a table row whether the keys act on their row. Only its controls are tab
 * stops, so that the way through the table does not lead through every row in view.
 */
export const CurrentRowContext = createContext(false)

/** Tells them whether the keys act on any row in view. If not, the buttons of all are tab stops. */
export const HasCurrentRowContext = createContext(false)

/** Tells them whether the details of their stock are open, and whether their row is expanded. */
export const RowStateContext = createContext({
  isSelected: false,
  isExpanded: false,
})
