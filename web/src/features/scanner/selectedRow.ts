import { createContext } from "react"

/** Tells the cells of a table row whether their row is the selected one. */
export const SelectedRowContext = createContext(false)

/** Tells them whether any row of the table is. */
export const HasSelectionContext = createContext(false)
