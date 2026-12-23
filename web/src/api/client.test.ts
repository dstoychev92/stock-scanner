import { describe, expect, it, vi } from "vitest"

import { apiDown, fakeApi, httpError, IDLE, ok, SCAN } from "@/test/fakeApi"

import { api, ApiError } from "./client"

async function failure(call: Promise<unknown>): Promise<ApiError> {
  const error: unknown = await call.then(
    () => null,
    (reason: unknown) => reason
  )
  if (!(error instanceof ApiError)) throw new Error("expected an ApiError")
  return error
}

describe("api", () => {
  it("returns the body of a good answer", async () => {
    fakeApi()
    expect(await api.latestScan()).toEqual(SCAN)
  })

  it("sends the body of a request", async () => {
    const fetchMock = fakeApi({ "POST /api/scan/run": ok(IDLE) })
    await api.runScan(true)
    const request = fetchMock.mock.calls[0]?.[0]
    expect(await request?.json()).toEqual({ update_prices: true })
  })

  it("escapes tickers in the address", async () => {
    const fetchMock = fakeApi({ "GET /api/stocks/%5EVIX/chart": ok({}) })
    await api.chart("^VIX", "5y")
    const url = new URL(fetchMock.mock.calls[0]?.[0].url ?? "")
    expect(url.pathname + url.search).toBe("/api/stocks/%5EVIX/chart?range=5y")
  })

  it("passes on the explanation of an error", async () => {
    fakeApi({ "GET /api/scan/latest": httpError(404, "No scan is stored.") })
    const error = await failure(api.latestScan())
    expect([error.status, error.message]).toEqual([404, "No scan is stored."])
  })

  it("explains an error without a text of its own", async () => {
    fakeApi({ "GET /api/meta": { status: 422, body: { detail: [{}] } } })
    const error = await failure(api.meta())
    expect(error.message).toBe("The server answered with an error (422).")
  })

  it("copes with an answer that is not JSON", async () => {
    vi.stubGlobal("fetch", () =>
      Promise.resolve(new Response("", { status: 500 }))
    )
    expect((await failure(api.meta())).status).toBe(500)
  })

  it("tells when the server cannot be reached", async () => {
    apiDown()
    const error = await failure(api.meta())
    expect(error.status).toBeNull()
    expect(error.message).toContain("does not answer")
  })
})
