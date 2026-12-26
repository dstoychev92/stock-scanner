/** Hooks that load and cache what the API serves. */

import {
  QueryClient,
  useMutation,
  useMutationState,
  useQuery,
  useQueryClient,
  useIsMutating,
} from "@tanstack/react-query"

import { api } from "./client"
import type {
  Alert,
  AlertCounts,
  Alerts,
  ChartRange,
  Check,
  Learning,
  LearningCount,
  ScanStatus,
  Split,
  StoredCheck,
  TransactionRequest,
  TransactionValues,
} from "./types"

const STATUS_POLL_MS = 1000
const REVIEW_POLL_MS = 3000
// How long a position is held changes at midnight, without any scan.
const PORTFOLIO_FRESH_MS = 10 * 60 * 1000

const keys = {
  meta: ["meta"],
  latestScan: ["scan", "latest"],
  latestBacktest: ["backtest", "latest"],
  status: ["scan-status"],
  charts: ["chart"],
  companies: ["company"],
  news: ["news"],
  explanations: ["explanation"],
  stockChances: ["stock-chance"],
  chanceModel: ["chance-model"],
  stockPlans: ["stock-plans"],
  planTests: ["plan-tests"],
  stockHistory: ["stock-history"],
  trackRecord: ["track-record"],
  loggedOutlooks: ["logged-outlooks"],
  companyStatus: ["company-status"],
  runScan: ["run-scan"],
  checks: ["check"],
  runCheck: ["run-check"],
  portfolio: ["portfolio"],
  portfolioPrefill: ["portfolio-prefill"],
  alerts: ["alerts"],
  currentAlerts: ["alerts", "current"],
  alertCounts: ["alerts", "count"],
  alertLog: ["alerts", "log"],
  markAlerts: ["mark-alerts"],
  learning: ["learning"],
  learningPage: ["learning", "all"],
  learningCount: ["learning", "count"],
  reviewLearning: ["review-learning"],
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

/** What a company does, from its stored profile, or that there is none. */
export function useCompany(ticker: string) {
  return useQuery({
    queryKey: [...keys.companies, ticker],
    queryFn: ({ signal }) => api.company(ticker, signal),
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

/** The newest assessment of a stock for the scan of a date, or why there is none. */
export function useExplanation(ticker: string, scanDate: string) {
  return useQuery({
    queryKey: [...keys.explanations, ticker, scanDate],
    queryFn: ({ signal }) => api.explanation(ticker, scanDate, signal),
  })
}

/** The chance of gain of a stock in the scan of a date, or why it has none. */
export function useStockChance(ticker: string, scanDate: string) {
  return useQuery({
    queryKey: [...keys.stockChances, ticker, scanDate],
    queryFn: ({ signal }) => api.stockChance(ticker, scanDate, signal),
  })
}

/** The model of the chance of gain and its check; a "not found" error if none is stored. */
export function useChanceModel() {
  return useQuery({
    queryKey: keys.chanceModel,
    queryFn: ({ signal }) => api.chanceModel(signal),
  })
}

/** How to act on a stock by each strategy, with the test of these rules in short. */
export function useStockPlans(ticker: string) {
  return useQuery({
    queryKey: [...keys.stockPlans, ticker],
    queryFn: ({ signal }) => api.stockPlans(ticker, signal),
  })
}

/** The whole tests of the plans; a "not found" error if none are stored. */
export function usePlanTests() {
  return useQuery({
    queryKey: keys.planTests,
    queryFn: ({ signal }) => api.planTests(signal),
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
        outdated
          .add(keys.latestScan)
          .add(keys.charts)
          .add(keys.news)
          .add(keys.stockPlans)
          .add(keys.portfolio)
          .add(keys.alerts)
      }
      if (isNew("backtest_run_id")) {
        outdated
          .add(keys.latestBacktest)
          .add(keys.planTests)
          .add(keys.stockPlans)
      }
      if (before && before.state !== status.state) {
        outdated.add(keys.companyStatus)
        // These are written or downloaded last, after the scan was stored.
        if (before.state === "running") {
          outdated
            .add(keys.latestScan)
            .add(keys.explanations)
            .add(keys.companies)
            .add(keys.stockChances)
            .add(keys.chanceModel)
            .add(keys.stockPlans)
            .add(keys.planTests)
            .add(keys.stockHistory)
            .add(keys.trackRecord)
            .add(keys.loggedOutlooks)
            .add(keys.portfolio)
            .add(keys.alerts)
            .add(keys.learning)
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

/** The newest stored check of a stock. It never starts one. */
export function useStoredCheck(ticker: string) {
  return useQuery({
    queryKey: [...keys.checks, ticker],
    queryFn: ({ signal }) => api.storedCheck(ticker, signal),
  })
}

export interface CheckOrder {
  ticker: string
  /** Whether to download again although there is a recent check. */
  refresh: boolean
}

/** Checks a stock. It goes on when the user leaves the page, and may cost money. */
export function useRunCheck() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationKey: keys.runCheck,
    mutationFn: ({ ticker, refresh }: CheckOrder) =>
      api.runCheck(ticker, refresh),
    onSuccess: async (check, { ticker }) => {
      const queryKey = [...keys.checks, ticker]
      // An older answer that is still on its way must not replace this one.
      await queryClient.cancelQueries({ queryKey })
      queryClient.setQueryData<StoredCheck>(queryKey, {
        ticker: check.ticker,
        check,
        empty: null,
      })
      if (check.origin !== "cached") {
        // It downloaded prices, news and the profile, and may have added to the history log.
        for (const outdated of [
          keys.portfolio,
          keys.companies,
          keys.news,
          keys.stockHistory,
          keys.trackRecord,
          keys.loggedOutlooks,
          keys.chanceModel,
        ]) {
          void queryClient.invalidateQueries({ queryKey: outdated })
        }
      }
      // The list marks the stocks with a text.
      void queryClient.invalidateQueries({ queryKey: keys.latestScan })
      // The check runs until its text is loaded, so that the details of the stock do not say in
      // between that nothing is written.
      await queryClient.invalidateQueries({
        queryKey: [...keys.explanations, check.ticker],
      })
    },
  })
}

/** The ticker that is being checked, from whichever button; null if none is. */
export function useRunningCheck(): string | null {
  const running = useMutationState({
    filters: { mutationKey: keys.runCheck, status: "pending" },
    select: (mutation) => (mutation.state.variables as CheckOrder).ticker,
  })
  return running.at(-1) ?? null
}

/** Why the last check failed, of one stock or of any; null if it did not. */
export function useCheckError(ticker?: string): Error | null {
  const errors = useMutationState({
    filters: {
      mutationKey: keys.runCheck,
      predicate: ({ state }) =>
        ticker === undefined ||
        (state.variables as CheckOrder).ticker === ticker,
    },
    select: (mutation) => mutation.state.error,
  })
  return errors.at(-1) ?? null
}

/** What the last check of a stock found out; null while one runs and if it failed. */
export function useCheckAnswer(ticker: string): Check | null {
  const answers = useMutationState({
    filters: {
      mutationKey: keys.runCheck,
      predicate: ({ state }) =>
        (state.variables as CheckOrder).ticker === ticker,
    },
    select: (mutation) => mutation.state.data as Check | undefined,
  })
  return answers.at(-1) ?? null
}

/** What the user recorded: all positions and the totals. */
export function usePortfolio() {
  return useQuery({
    queryKey: [...keys.portfolio, "all"],
    queryFn: ({ signal }) => api.portfolio(signal),
    staleTime: PORTFOLIO_FRESH_MS,
  })
}

/** One position in full; a "not found" error if no first purchase has this id. */
export function usePosition(id: number) {
  return useQuery({
    queryKey: [...keys.portfolio, "position", id],
    queryFn: ({ signal }) => api.position(id, signal),
    staleTime: PORTFOLIO_FRESH_MS,
  })
}

/** What the forms for a stock start with. Asked for each time a form opens, never kept. */
export function usePortfolioPrefill(ticker: string) {
  return useQuery({
    queryKey: [...keys.portfolioPrefill, ticker],
    queryFn: ({ signal }) => api.portfolioPrefill(ticker, signal),
    gcTime: 0,
  })
}

/** A change of the records, after which the portfolio and its alerts are loaded again. */
function useChangeOfPortfolio<T, R>(change: (order: T) => Promise<R>) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationKey: keys.portfolio,
    mutationFn: change,
    // Also after a refusal: its reason can be a change in another window.
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: keys.portfolio })
      void queryClient.invalidateQueries({ queryKey: keys.alerts })
    },
  })
}

/** Whether a change of the records is being saved. */
export function useIsPortfolioChanging(): boolean {
  return useIsMutating({ mutationKey: keys.portfolio }) > 0
}

export function useAddTransaction() {
  return useChangeOfPortfolio((request: TransactionRequest) =>
    api.addTransaction(request)
  )
}

export function useChangeTransaction() {
  return useChangeOfPortfolio(
    ({ id, values }: { id: number; values: TransactionValues }) =>
      api.changeTransaction(id, values)
  )
}

export function useDeleteTransaction() {
  return useChangeOfPortfolio((id: number) => api.deleteTransaction(id))
}

/** Stores whether a split changed the number of the user's shares. */
export function useDecideSplit() {
  return useChangeOfPortfolio(
    ({
      ticker,
      date,
      applied,
    }: Pick<Split, "date" | "applied"> & { ticker: string }) =>
      api.decideSplit(ticker, date, applied)
  )
}

/** The current alerts for the held stocks, with the rules. */
export function useAlerts() {
  return useQuery({
    queryKey: keys.currentAlerts,
    queryFn: ({ signal }) => api.alerts(signal),
    staleTime: PORTFOLIO_FRESH_MS,
  })
}

/** How many current alerts are not marked as seen. */
export function useAlertCounts() {
  return useQuery({
    queryKey: keys.alertCounts,
    queryFn: ({ signal }) => api.alertCounts(signal),
    staleTime: PORTFOLIO_FRESH_MS,
  })
}

/** Every alert that was ever logged, and what the price did after each. */
export function useAlertLog() {
  return useQuery({
    queryKey: keys.alertLog,
    queryFn: ({ signal }) => api.alertLog(signal),
    staleTime: PORTFOLIO_FRESH_MS,
  })
}

/**
 * Marks alerts, and shows the mark at once: `change` says which mark an alert will have. The marks
 * from before come back if the server refuses. The counts are always those of the server.
 */
function useMarkAlerts<T>(
  send: (order: T) => Promise<AlertCounts>,
  change: (alert: Alert, order: T) => Alert["seen_at"]
) {
  const queryClient = useQueryClient()
  const update = (mark: (alert: Alert) => Alert["seen_at"]) => {
    const changed = (alert: Alert) => ({ ...alert, seen_at: mark(alert) })
    queryClient.setQueryData<Alerts>(
      keys.currentAlerts,
      (alerts) =>
        alerts && {
          ...alerts,
          market: alerts.market && changed(alerts.market),
          groups: alerts.groups.map((group) => ({
            ...group,
            alerts: group.alerts.map(changed),
          })),
        }
    )
  }
  return useMutation({
    mutationKey: keys.markAlerts,
    mutationFn: send,
    onMutate: async (order) => {
      // An older answer that is still on its way must not replace the new marks.
      await queryClient.cancelQueries({ queryKey: keys.alerts })
      const before = new Map<Alert["id"], Alert["seen_at"]>()
      update((alert) => {
        const seenAt = change(alert, order)
        if (seenAt !== alert.seen_at) before.set(alert.id, alert.seen_at)
        return seenAt
      })
      return before
    },
    onSuccess: (counts) => {
      queryClient.setQueryData(keys.alertCounts, counts)
      queryClient.setQueryData<Alerts>(
        keys.currentAlerts,
        (alerts) => alerts && { ...alerts, counts }
      )
    },
    // Only the marks of this attempt: another one may have worked in the meantime.
    onError: (_error, _order, before) => {
      update((alert) => {
        const seenAt = before?.get(alert.id)
        return seenAt === undefined ? alert.seen_at : seenAt
      })
    },
    onSettled: () => {
      // The last of several marks loads again, or the answer would lack the later ones.
      if (queryClient.isMutating({ mutationKey: keys.markAlerts }) > 1) return
      void queryClient.invalidateQueries({ queryKey: keys.alerts })
      void queryClient.invalidateQueries({ queryKey: keys.portfolio })
    },
  })
}

/** Marks an alert as seen, or takes the mark away. */
export function useMarkAlert() {
  return useMarkAlerts(
    ({ id, seen }: { id: number; seen: boolean }) => api.markAlert(id, seen),
    (alert, { id, seen }) =>
      alert.id !== id ? alert.seen_at : seen ? new Date().toISOString() : null
  )
}

/** Marks all current alerts as seen. */
export function useMarkAllAlertsSeen() {
  return useMarkAlerts(
    () => api.markAllAlertsSeen(),
    (alert) => alert.seen_at ?? new Date().toISOString()
  )
}

/**
 * The newest review of the results, the proposals and what was approved. Asked for again and again
 * while the server makes a review that this page did not ask for, or did before a reload.
 */
export function useLearning() {
  const queryClient = useQueryClient()
  return useQuery({
    queryKey: keys.learningPage,
    queryFn: async ({ signal }) => {
      const learning = await api.learning(signal)
      showWaiting(queryClient, learning)
      return learning
    },
    // When the next review is due changes with the day, without any scan.
    staleTime: PORTFOLIO_FRESH_MS,
    refetchInterval: (query) =>
      query.state.data?.review_running ? REVIEW_POLL_MS : false,
  })
}

/** How many proposals wait for the user. */
export function useLearningCount() {
  return useQuery({
    queryKey: keys.learningCount,
    queryFn: ({ signal }) => api.learningCount(signal),
    staleTime: PORTFOLIO_FRESH_MS,
  })
}

/** The number beside the navigation follows what the page shows. */
function showWaiting(queryClient: QueryClient, { waiting }: Learning) {
  queryClient.setQueryData<LearningCount>(keys.learningCount, { waiting })
}

/** Shows the answer to a change, which has everything about learning in it. */
async function showLearning(queryClient: QueryClient, learning: Learning) {
  // An older answer that is still on its way must not replace this one.
  await queryClient.cancelQueries({ queryKey: keys.learning })
  queryClient.setQueryData(keys.learningPage, learning)
  showWaiting(queryClient, learning)
}

/** Makes a review, which takes about a minute. It goes on when the user leaves the page. */
export function useReviewLearning() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationKey: keys.reviewLearning,
    mutationFn: () => api.reviewLearning(),
    onSuccess: (learning) => showLearning(queryClient, learning),
    // Another window may have started one: show that it runs.
    onError: () => queryClient.invalidateQueries({ queryKey: keys.learning }),
  })
}

/** A review that was asked for here, and what came of it. */
export interface ReviewRequest {
  isPending: boolean
  submittedAt: number
  message: string | null
  error: Error | null
}

/** The last review that was asked for here; null if none was. */
export function useLastReviewRequest(): ReviewRequest | null {
  const requests = useMutationState({
    filters: { mutationKey: keys.reviewLearning },
    select: ({ state }) => ({
      isPending: state.status === "pending",
      submittedAt: state.submittedAt,
      message: (state.data as Learning | undefined)?.message ?? null,
      error: state.error,
    }),
  })
  return requests.at(-1) ?? null
}

/** What the user decides, by the id of the proposal or lesson or the version of the weights. */
export interface LearningDecision {
  kind: "approve" | "reject" | "undo" | "remove"
  id: number
}

function sendDecision({ kind, id }: LearningDecision): Promise<Learning> {
  switch (kind) {
    case "undo":
      return api.undoWeight(id)
    case "remove":
      return api.removeLesson(id)
    default:
      return api.decideProposal(id, kind)
  }
}

/**
 * Puts a decision into effect. No stored rating changes, only those of the next scan run, but the
 * shares of the parts in the meta data are those of the weights in effect.
 */
export function useDecideLearning() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: sendDecision,
    onSuccess: async (learning, { kind }) => {
      await showLearning(queryClient, learning)
      if (kind === "approve" || kind === "undo") {
        void queryClient.invalidateQueries({ queryKey: keys.meta })
      }
    },
    // The reason can be a decision in another window.
    onError: () => queryClient.invalidateQueries({ queryKey: keys.learning }),
  })
}

/** Asks again for everything that could not be loaded. */
export function useReloadFailed() {
  const queryClient = useQueryClient()
  return () =>
    void queryClient.refetchQueries({
      predicate: (query) => query.state.status === "error",
    })
}
