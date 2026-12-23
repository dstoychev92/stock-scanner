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

/** The status of the daily pipeline, asked for every second while it runs. */
export function useScanStatus() {
  const queryClient = useQueryClient()
  return useQuery({
    queryKey: keys.status,
    queryFn: async ({ signal }) => {
      const before = queryClient.getQueryData<ScanStatus>(keys.status)
      const status = await api.scanStatus(signal)
      if (before && status.run_id !== null && status.run_id !== before.run_id) {
        // A new scan was stored: the old scan, backtest and charts are out of date.
        void queryClient.invalidateQueries({ queryKey: keys.latestScan })
        void queryClient.invalidateQueries({ queryKey: keys.latestBacktest })
        void queryClient.invalidateQueries({ queryKey: keys.charts })
      }
      return status
    },
    staleTime: 0,
    refetchInterval: (query) =>
      query.state.data?.state === "running" ? STATUS_POLL_MS : false,
  })
}

/** Starts the daily pipeline: update the prices, rate all stocks, store the result. */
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
