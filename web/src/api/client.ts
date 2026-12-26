/** The one way to call the API. */

import createClient from "openapi-fetch"

import type { paths } from "./schema"
import type {
  AlertCounts,
  AlertLog,
  Alerts,
  Backtest,
  ChanceModel,
  Chart,
  ChartRange,
  Check,
  Company,
  CompanyStatus,
  ExplanationAnswer,
  Learning,
  LearningCount,
  LoggedOutlooks,
  Meta,
  News,
  PlanTests,
  Portfolio,
  PortfolioPrefill,
  PositionDetails,
  RecordedTransaction,
  Scan,
  ScanStatus,
  Split,
  StockChance,
  StockHistory,
  StockPlans,
  StoredCheck,
  TrackRecord,
  TransactionRequest,
  TransactionValues,
} from "./types"

/** A request that failed. `status` is null if no answer came at all. */
export class ApiError extends Error {
  readonly status: number | null

  constructor(message: string, status: number | null) {
    super(message)
    this.name = "ApiError"
    this.status = status
  }
}

/** Whether the API answered that it does not have what was asked for. */
export function isNotFound(error: Error | null): boolean {
  return error instanceof ApiError && error.status === 404
}

const client = createClient<paths>({
  baseUrl: window.location.origin,
  // Looked up per call, so that tests can replace it.
  fetch: (request) => fetch(request),
})

export const api = {
  meta: (signal?: AbortSignal): Promise<Meta> =>
    answer(client.GET("/api/meta", { signal })),

  latestScan: (signal?: AbortSignal): Promise<Scan> =>
    answer(client.GET("/api/scan/latest", { signal })),

  latestBacktest: (signal?: AbortSignal): Promise<Backtest> =>
    answer(client.GET("/api/backtest/latest", { signal })),

  scanStatus: (signal?: AbortSignal): Promise<ScanStatus> =>
    answer(client.GET("/api/scan/status", { signal })),

  runScan: (updatePrices: boolean): Promise<ScanStatus> =>
    answer(
      client.POST("/api/scan/run", { body: { update_prices: updatePrices } })
    ),

  chart: (
    ticker: string,
    range: ChartRange,
    signal?: AbortSignal
  ): Promise<Chart> =>
    answer(
      client.GET("/api/stocks/{ticker}/chart", {
        params: { path: { ticker }, query: { range } },
        signal,
      })
    ),

  company: (ticker: string, signal?: AbortSignal): Promise<Company> =>
    answer(
      client.GET("/api/stocks/{ticker}/company", {
        params: { path: { ticker } },
        signal,
      })
    ),

  news: (ticker: string, limit: number, signal?: AbortSignal): Promise<News> =>
    answer(
      client.GET("/api/stocks/{ticker}/news", {
        params: { path: { ticker }, query: { limit } },
        signal,
      })
    ),

  explanation: (
    ticker: string,
    scanDate: string,
    signal?: AbortSignal
  ): Promise<ExplanationAnswer> =>
    answer(
      client.GET("/api/stocks/{ticker}/explanation", {
        params: { path: { ticker }, query: { scan_date: scanDate } },
        signal,
      })
    ),

  stockChance: (
    ticker: string,
    scanDate: string,
    signal?: AbortSignal
  ): Promise<StockChance> =>
    answer(
      client.GET("/api/stocks/{ticker}/chance", {
        params: { path: { ticker }, query: { scan_date: scanDate } },
        signal,
      })
    ),

  chanceModel: (signal?: AbortSignal): Promise<ChanceModel> =>
    answer(client.GET("/api/chance", { signal })),

  stockPlans: (ticker: string, signal?: AbortSignal): Promise<StockPlans> =>
    answer(
      client.GET("/api/stocks/{ticker}/plans", {
        params: { path: { ticker } },
        signal,
      })
    ),

  planTests: (signal?: AbortSignal): Promise<PlanTests> =>
    answer(client.GET("/api/plans", { signal })),

  stockHistory: (ticker: string, signal?: AbortSignal): Promise<StockHistory> =>
    answer(
      client.GET("/api/stocks/{ticker}/history", {
        params: { path: { ticker } },
        signal,
      })
    ),

  storedCheck: (ticker: string, signal?: AbortSignal): Promise<StoredCheck> =>
    answer(
      client.GET("/api/stocks/{ticker}/check", {
        params: { path: { ticker } },
        signal,
      })
    ),

  runCheck: (ticker: string, refresh: boolean): Promise<Check> =>
    answer(
      client.POST("/api/stocks/{ticker}/check", {
        params: { path: { ticker } },
        body: { refresh },
      })
    ),

  trackRecord: (signal?: AbortSignal): Promise<TrackRecord> =>
    answer(client.GET("/api/track-record", { signal })),

  loggedOutlooks: (signal?: AbortSignal): Promise<LoggedOutlooks> =>
    answer(client.GET("/api/history/outlooks", { signal })),

  companyStatus: (signal?: AbortSignal): Promise<CompanyStatus> =>
    answer(client.GET("/api/company/status", { signal })),

  portfolio: (signal?: AbortSignal): Promise<Portfolio> =>
    answer(client.GET("/api/portfolio", { signal })),

  position: (id: number, signal?: AbortSignal): Promise<PositionDetails> =>
    answer(
      client.GET("/api/portfolio/positions/{position_id}", {
        params: { path: { position_id: id } },
        signal,
      })
    ),

  portfolioPrefill: (
    ticker: string,
    signal?: AbortSignal
  ): Promise<PortfolioPrefill> =>
    answer(
      client.GET("/api/portfolio/prefill/{ticker}", {
        params: { path: { ticker } },
        signal,
      })
    ),

  addTransaction: (request: TransactionRequest): Promise<RecordedTransaction> =>
    answer(client.POST("/api/portfolio/transactions", { body: request })),

  changeTransaction: (
    id: number,
    values: TransactionValues
  ): Promise<RecordedTransaction> =>
    answer(
      client.PUT("/api/portfolio/transactions/{transaction_id}", {
        params: { path: { transaction_id: id } },
        body: values,
      })
    ),

  deleteTransaction: async (id: number): Promise<void> => {
    await send(
      client.DELETE("/api/portfolio/transactions/{transaction_id}", {
        params: { path: { transaction_id: id } },
      })
    )
  },

  decideSplit: (
    ticker: string,
    date: string,
    applied: boolean
  ): Promise<Split> =>
    answer(
      client.PUT("/api/portfolio/splits/{ticker}/{day}", {
        params: { path: { ticker, day: date } },
        body: { applied },
      })
    ),

  alerts: (signal?: AbortSignal): Promise<Alerts> =>
    answer(client.GET("/api/alerts", { signal })),

  alertCounts: (signal?: AbortSignal): Promise<AlertCounts> =>
    answer(client.GET("/api/alerts/count", { signal })),

  alertLog: (signal?: AbortSignal): Promise<AlertLog> =>
    answer(client.GET("/api/alerts/log", { signal })),

  markAlert: (id: number, seen: boolean): Promise<AlertCounts> => {
    const params = { path: { alert_id: id } }
    return answer(
      seen
        ? client.PUT("/api/alerts/{alert_id}/seen", { params })
        : client.DELETE("/api/alerts/{alert_id}/seen", { params })
    )
  },

  markAllAlertsSeen: (): Promise<AlertCounts> =>
    answer(client.PUT("/api/alerts/seen")),

  learning: (signal?: AbortSignal): Promise<Learning> =>
    answer(client.GET("/api/learning", { signal })),

  learningCount: (signal?: AbortSignal): Promise<LearningCount> =>
    answer(client.GET("/api/learning/count", { signal })),

  reviewLearning: (): Promise<Learning> =>
    answer(client.POST("/api/learning/review", { body: {} })),

  decideProposal: (
    id: number,
    decision: "approve" | "reject"
  ): Promise<Learning> => {
    const init = { params: { path: { proposal_id: id } }, body: {} }
    return answer(
      decision === "approve"
        ? client.POST("/api/learning/proposals/{proposal_id}/approve", init)
        : client.POST("/api/learning/proposals/{proposal_id}/reject", init)
    )
  },

  undoWeight: (version: number): Promise<Learning> =>
    answer(
      client.POST("/api/learning/weights/{version}/undo", {
        params: { path: { version } },
        body: {},
      })
    ),

  removeLesson: (id: number): Promise<Learning> =>
    answer(
      client.DELETE("/api/learning/lessons/{lesson_id}", {
        params: { path: { lesson_id: id } },
      })
    ),
}

/** The files of the portfolio, for links that download them. */
export const PORTFOLIO_FILES = {
  transactions: "/api/portfolio/export/transactions.csv",
  positions: "/api/portfolio/export/positions.csv",
} satisfies Record<string, keyof paths>

type Call<T> = Promise<{ data?: T; error?: unknown; response: Response }>

/** The body of a good answer. */
async function answer<T>(call: Call<T>): Promise<T> {
  const { data, response } = await send(call)
  if (data === undefined) throw failure(undefined, response)
  return data
}

/** A good answer, which can be without a body. */
async function send<T>(call: Call<T>): Call<T> {
  let result
  try {
    result = await call
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      throw error
    }
    throw new ApiError("The app's server does not answer.", null)
  }
  if (!result.response.ok) throw failure(result.error, result.response)
  return result
}

function failure(error: unknown, { status }: Response): ApiError {
  return new ApiError(
    detail(error) ?? `The server answered with an error (${status}).`,
    status
  )
}

/** The API's own explanation; invalid input has a list there instead of a text. */
function detail(body: unknown): string | null {
  if (typeof body === "object" && body !== null && "detail" in body) {
    return typeof body.detail === "string" ? body.detail : null
  }
  return null
}
