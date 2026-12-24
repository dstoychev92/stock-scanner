/** Hooks that load and cache what the API serves. */

import {
  QueryClient,
  useMutation,
  useMutationState,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query"

import { api } from "./client"
import type { ChartRange, ScanStatus } from "./types"

const STATUS_POLL_MS = 1000

const keys = {
  meta: ["meta"],
  latestScan: ["scan", "latest"],
  latestBacktest: ["backtest", "latest"],
  status: ["scan-status"],
  charts: ["chart"],
  news: ["news"],
  explanations: ["explanation"],
  stockHistory: ["stock-history"],
  trackRecord: ["track-record"],
  loggedOutlooks: ["logged-outlooks"],
  companyStatus: ["company-status"],
  runScan: ["run-scan"],
}

export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      // The server runs on this computer: if it does not answer now, the user
      // should know at once. Its data changes only when a scan runs.
      queries: { retry: false, staleTime: Infinity, networkMode: "always" },
      mutations: { networkMode: "always" },
    },
  })
}

export function useMeta() {
  return useQuery({
    queryKey: keys.meta,
    queryFn: ({ signal }) => api.meta(signal),
  })
}

export function useLatestScan() {
  return useQuery({
    queryKey: keys.latestScan,
    queryFn: ({ signal }) => api.latestScan(signal),
  })
}

/** The statistics of past signals and ratings; a "not found" error if none are stored. */
export function useLatestBacktest() {
  return useQuery({
    queryKey: keys.latestBacktest,
    queryFn: ({ signal }) => api.latestBacktest(signal),
  })
}

export function useChart(ticker: string, range: ChartRange) {
  return useQuery({
    queryKey: [...keys.charts, ticker, range],
    queryFn: ({ signal }) => api.chart(ticker, range, signal),
    // Until another range is loaded the chart stays, but never that of another stock.
    placeholderData: (previous) =>
      previous?.ticker === ticker ? previous : undefined,
  })
}

/** The newest stored news of a stock, at most `limit` items. */
export function useNews(ticker: string, limit: number) {
  return useQuery({
    queryKey: [...keys.news, ticker, limit],
    queryFn: ({ signal }) => api.news(ticker, limit, signal),
    // The items stay while more are loaded, but never those of another stock.
    placeholderData: (previous) =>
      previous?.ticker === ticker ? previous : undefined,
  })
}

/** The explanation of a stock for the scan of a date, or why there is none. */
export function useExplanation(ticker: string, scanDate: string) {
  return useQuery({
    queryKey: [...keys.explanations, ticker, scanDate],
    queryFn: ({ signal }) => api.explanation(ticker, scanDate, signal),
  })
}

/** The newest log entries of a stock, as many as the settings say. */
export function useStockHistory(ticker: string) {
  return useQuery({
    queryKey: [...keys.stockHistory, ticker],
    queryFn: ({ signal }) => api.stockHistory(ticker, signal),
  })
}

/** How good the logged outlooks were. */
export function useTrackRecord() {
  return useQuery({
    queryKey: keys.trackRecord,
    queryFn: ({ signal }) => api.trackRecord(signal),
  })
}

/** The newest logged outlooks, as many as the settings say. */
export function useLoggedOutlooks() {
  return useQuery({
    queryKey: keys.loggedOutlooks,
    queryFn: ({ signal }) => api.loggedOutlooks(signal),
  })
}

/** How complete and how old the stored company figures are. */
export function useCompanyStatus() {
  return useQuery({
    queryKey: keys.companyStatus,
    queryFn: ({ signal }) => api.companyStatus(signal),
  })
}

/** The status of the daily pipeline, asked for every second while it runs. */
export function useScanStatus() {
  const queryClient = useQueryClient()
  return useQuery({
    queryKey: keys.status,
    queryFn: async ({ signal }) => {
      const before = queryClient.getQueryData<ScanStatus>(keys.status)
      const status = await api.scanStatus(signal)
      const isNew = (id: "run_id" | "backtest_run_id") =>
        before && status[id] !== null && status[id] !== before[id]
      const outdated = new Set<string[]>()
      // A run can store a second scan, with the company figures that it downloaded.
      if (isNew("run_id")) {
        outdated.add(keys.latestScan).add(keys.charts).add(keys.news)
      }
      if (isNew("backtest_run_id")) outdated.add(keys.latestBacktest)
      if (before && before.state !== status.state) {
        outdated.add(keys.companyStatus)
        // The explanations and the history log are written last, after the scan was stored.
        if (before.state === "running") {
          outdated
            .add(keys.latestScan)
            .add(keys.explanations)
            .add(keys.stockHistory)
            .add(keys.trackRecord)
            .add(keys.loggedOutlooks)
        }
      }
      for (const queryKey of outdated) {
        void queryClient.invalidateQueries({ queryKey })
      }
      return status
    },
    staleTime: 0,
    refetchInterval: (query) =>
      query.state.data?.state === "running" ? STATUS_POLL_MS : false,
  })
}

/** Starts the daily pipeline: prices, ratings, company data. */
export function useRunScan() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationKey: keys.runScan,
    mutationFn: () => api.runScan(true),
    onSuccess: (status) => {
      queryClient.setQueryData(keys.status, status)
    },
    // Another window may have started a run: show that one.
    onError: () => queryClient.invalidateQueries({ queryKey: keys.status }),
  })
}

/** Why the last attempt to start the pipeline was refused, from whichever button. */
export function useRunScanError(): Error | null {
  const errors = useMutationState({
    filters: { mutationKey: keys.runScan },
    select: (mutation) => mutation.state.error,
  })
  return errors.at(-1) ?? null
}

/** Asks again for everything that could not be loaded. */
export function useReloadFailed() {
  const queryClient = useQueryClient()
  return () =>
    void queryClient.refetchQueries({
      predicate: (query) => query.state.status === "error",
    })
}
