import "@testing-library/jest-dom/vitest"

import { cleanup, configure } from "@testing-library/react"
import { afterEach, vi } from "vitest"

// Longer than the pause between two status requests.
configure({ asyncUtilTimeout: 4000 })

afterEach(() => {
  cleanup()
  vi.useRealTimers()
})
