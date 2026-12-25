import { useCallback, useMemo, useRef, useState } from "react"

import type { Meta, Scan, Strategy } from "@/api/types"
import { Button } from "@/components/ui/button"
import { useMediaQuery, WIDE_WINDOW } from "@/lib/useMediaQuery"

import { DetailsPanel } from "./DetailsPanel"
import { ExcludedDetails } from "./ExcludedDetails"
import { ExcludedTable } from "./ExcludedTable"
import { ExclusionCounts } from "./ExclusionCounts"
import { filterExcluded, filterRated } from "./filterStocks"
import { RatedTable } from "./RatedTable"
import { StockDetails } from "./StockDetails"
import { Toolbar } from "./Toolbar"
import { useScannerView } from "./useScannerView"
import { NO_FILTERS } from "./view"

/** The list of stocks with its filters, and the details of the selected one. */
export function StockBrowser({ scan, meta }: { scan: Scan; meta: Meta }) {
  const [view, onChange, onOpenView] = useScannerView(meta)
  const hasRoom = useMediaQuery(WIDE_WINDOW)
  const tableRef = useRef<HTMLTableElement>(null)

  // The row that the keys act on. It follows the selection, and stays after closing the details.
  const [current, setCurrent] = useState(view.selected)
  const [lastSelected, setLastSelected] = useState(view.selected)
  if (view.selected !== lastSelected) {
    setLastSelected(view.selected)
    if (view.selected !== null) setCurrent(view.selected)
  }

  const rated = useMemo(
    () => filterRated(scan.rows, view, meta),
    [scan.rows, view, meta]
  )
  const excluded = useMemo(
    () => filterExcluded(scan.excluded, view),
    [scan.excluded, view]
  )
  const sectors = useMemo(
    () =>
      [
        ...new Set([...scan.rows, ...scan.excluded].map((row) => row.sector)),
      ].sort(),
    [scan]
  )

  const focusTable = useCallback(() => {
    tableRef.current?.focus({ preventScroll: true })
  }, [])
  const close = useCallback(() => {
    onChange({ selected: null, plan: null })
    focusTable()
  }, [onChange, focusTable])

  // Counts the clicks on "How to act": each brings the plan into view, also the same one again.
  const [planRequest, setPlanRequest] = useState(0)
  const openPlan = (ticker: string, plan: Strategy) => {
    setPlanRequest((count) => count + 1)
    // The back button leads back to the list as it was.
    if (ticker !== view.selected || plan !== view.plan) {
      onOpenView({ selected: ticker, plan })
    }
  }

  const isFiltered =
    view.search !== "" ||
    view.sector !== null ||
    (!view.showExcluded &&
      (view.group !== null ||
        view.warning !== null ||
        view.withoutWarnings ||
        view.bestStrategy !== null ||
        view.minRating > 0 ||
        view.withExplanation))
  const clear = () => {
    onChange(NO_FILTERS)
  }
  const empty = (
    <div className="flex flex-col items-center gap-2 px-4 py-12">
      <p>
        {isFiltered
          ? "No stock matches these filters."
          : "There are no stocks in this list."}
      </p>
      {isFiltered && (
        <Button size="sm" variant="outline" onClick={clear}>
          Clear filters
        </Button>
      )}
    </div>
  )

  // Also shown while a filter hides its row; only for a ticker in the shown list.
  const isSelected = ({ ticker }: { ticker: string }) =>
    ticker === view.selected
  const ratedStock = view.showExcluded ? undefined : scan.rows.find(isSelected)
  const excludedStock = view.showExcluded
    ? scan.excluded.find(isSelected)
    : undefined
  const selected = ratedStock ?? excludedStock

  return (
    <div className="flex h-full min-h-80 flex-col gap-2">
      <Toolbar
        meta={meta}
        view={view}
        onChange={onChange}
        sectors={sectors}
        ratedCount={scan.rows.length}
        excludedCount={scan.excluded.length}
        shownCount={view.showExcluded ? excluded.length : rated.length}
        signsOnlyCount={scan.signs_only_count}
        isSignsOnly={scan.signs_only}
        isFiltered={isFiltered}
        onClear={clear}
      />
      {view.showExcluded && <ExclusionCounts scan={scan} meta={meta} />}
      <div className="flex min-h-0 flex-1 gap-3">
        <div className="flex min-w-0 flex-1 flex-col">
          {view.showExcluded ? (
            <ExcludedTable
              meta={meta}
              rows={excluded}
              view={view}
              onChange={onChange}
              current={current}
              onCurrent={setCurrent}
              tableRef={tableRef}
              empty={empty}
            />
          ) : (
            <RatedTable
              scan={scan}
              meta={meta}
              rows={rated}
              view={view}
              onChange={onChange}
              current={current}
              onCurrent={setCurrent}
              onOpenPlan={openPlan}
              tableRef={tableRef}
              empty={empty}
            />
          )}
        </div>
        {selected && (
          <DetailsPanel
            title={`Details of ${selected.ticker}`}
            coversTable={!hasRoom}
            onClose={close}
            onClosed={focusTable}
          >
            {ratedStock && (
              <StockDetails
                row={ratedStock}
                scan={scan}
                meta={meta}
                plan={view.plan}
                planRequest={planRequest}
                onPlan={(plan) => {
                  onChange({ plan })
                }}
                onOpenPlan={(plan) => {
                  openPlan(ratedStock.ticker, plan)
                }}
                onClose={close}
                coversTable={!hasRoom}
              />
            )}
            {excludedStock && (
              <ExcludedDetails
                stock={excludedStock}
                meta={meta}
                onClose={close}
                coversTable={!hasRoom}
              />
            )}
          </DetailsPanel>
        )}
      </div>
    </div>
  )
}
