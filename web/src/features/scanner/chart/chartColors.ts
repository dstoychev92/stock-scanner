/** The colours of the price chart. It is drawn on a canvas, which cannot use the CSS variables. */

export interface ChartColors {
  text: string
  grid: string
  /** Bars that closed higher are hollow, the others filled. */
  up: string
  down: string
  background: string
  volume: string
  level: string
  /** The prices of a plan: neutral, so that no line looks like a warning or a promise. */
  plan: string
  /** By the position of the average, shortest first. */
  averages: string[]
}

// The three hues are told apart with colour blindness too, on both backgrounds.
export const LIGHT: ChartColors = {
  text: "#666666",
  grid: "#eeeeee",
  up: "#8a8a8a",
  down: "#333333",
  background: "#ffffff",
  volume: "#c4c4c4",
  level: "#666666",
  plan: "#111111",
  averages: ["#257de0", "#f47230", "#00b894"],
}

export const DARK: ChartColors = {
  text: "#9c9c9c",
  grid: "#242424",
  up: "#8a8a8a",
  down: "#d6d6d6",
  background: "#101010",
  volume: "#4a4a4a",
  level: "#a0a0a0",
  plan: "#f2f2f2",
  averages: ["#338ced", "#e76624", "#00a888"],
}
