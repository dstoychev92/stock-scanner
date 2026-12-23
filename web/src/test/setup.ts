import "@testing-library/jest-dom/vitest"

import { cleanup, configure } from "@testing-library/react"
import { afterEach, vi } from "vitest"

// Longer than the pause between two status requests.
configure({ asyncUtilTimeout: 4000 })

afterEach(() => {
  cleanup()
  vi.useRealTimers()
})

// Missing in jsdom. Without a layout no media query matches.
window.matchMedia = (query) =>
  Object.assign(new EventTarget(), {
    matches: false,
    media: query,
    onchange: null,
    addListener: () => undefined,
    removeListener: () => undefined,
  })

// Missing in jsdom, and used by the components from shadcn/ui.
Element.prototype.hasPointerCapture = () => false
Element.prototype.scrollIntoView = () => undefined
globalThis.ResizeObserver = class {
  observe() {
    // Nothing ever changes its size.
  }
  unobserve() {
    // See observe.
  }
  disconnect() {
    // See observe.
  }
}
