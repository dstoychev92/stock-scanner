import { Link } from "react-router"

import { PORTFOLIO_FILES } from "@/api/client"
import { useMeta, usePortfolio } from "@/api/queries"
import type { Meta, Portfolio } from "@/api/types"
import { SCANNER } from "@/app/sections"
import { LoadState } from "@/components/LoadState"
import { Message } from "@/components/Message"
import { Notes } from "@/components/Notes"
import { PageSection } from "@/components/PageSection"

import { BrokenHistories } from "./BrokenHistories"
import { PortfolioNotices } from "./PortfolioNotices"
import { CLOSED_COLUMNS, OPEN_COLUMNS } from "./positionColumns"
import { PositionTable } from "./PositionTable"
import { Totals } from "./Totals"

/** What the user bought and sold, as recorded here, and what became of it. */
export function PortfolioPage() {
  const { data: portfolio, error } = usePortfolio()
  const meta = useMeta()
  if (portfolio && meta.data) {
    const { open_positions, closed_positions, broken } = portfolio
    return open_positions.length + closed_positions.length + broken.length ===
      0 ? (
      <Empty portfolio={portfolio} />
    ) : (
      <Positions portfolio={portfolio} meta={meta.data} />
    )
  }
  return (
    <LoadState
      error={error ?? meta.error}
      loadingTitle="Loading the portfolio"
      failedTitle="The portfolio could not be loaded"
    />
  )
}

function Empty({ portfolio }: { portfolio: Portfolio }) {
  return (
    <Message title="Nothing is recorded yet">
      <p>
        After you bought a stock, press &quot;Buy&quot; at the end of its row in
        the{" "}
        <Link to={SCANNER.path} className="underline underline-offset-2">
          Scanner
        </Link>{" "}
        and type in the price and the number of shares. For a stock that is not
        in the list, check it first with the box at the top: the page of the
        check has the same button.
      </p>
      <Notes notes={portfolio.notes} />
    </Message>
  )
}

function Positions({ portfolio, meta }: { portfolio: Portfolio; meta: Meta }) {
  const {
    open_positions: open,
    closed_positions: closed,
    benchmark,
  } = portfolio
  return (
    <div className="flex flex-col gap-6">
      <Totals portfolio={portfolio} />
      <PortfolioNotices portfolio={portfolio} />
      <BrokenHistories broken={portfolio.broken} />
      <PageSection text={{ name: "Open positions" }}>
        {open.length > 0 ? (
          <>
            <PositionTable
              label="Open positions"
              columns={OPEN_COLUMNS}
              positions={open}
              benchmark={benchmark}
              meta={meta}
              canSell
            />
            {open.some(({ purchases }) => purchases.length > 1) && (
              <p className="text-xs text-muted-foreground">
                Rating, invalidation level and plan are those of the newest
                purchase. The page of a position has them for each one.
              </p>
            )}
          </>
        ) : (
          <p className="text-muted-foreground">You hold no recorded stock.</p>
        )}
      </PageSection>
      {closed.length > 0 && (
        <PageSection text={{ name: "Closed positions" }}>
          <PositionTable
            label="Closed positions"
            columns={CLOSED_COLUMNS}
            positions={closed}
            benchmark={benchmark}
            meta={meta}
          />
        </PageSection>
      )}
      <PageSection text={{ name: "Export" }}>
        <p className="flex gap-4">
          <FileLink path={PORTFOLIO_FILES.transactions}>
            Transactions (CSV)
          </FileLink>
          <FileLink path={PORTFOLIO_FILES.positions}>Positions (CSV)</FileLink>
        </p>
      </PageSection>
      <Notes notes={portfolio.notes} />
    </div>
  )
}

function FileLink({ path, children }: { path: string; children: string }) {
  return (
    <a href={path} download className="underline underline-offset-2">
      {children}
    </a>
  )
}
