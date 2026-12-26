import { Link, Navigate, useParams } from "react-router"

import { isNotFound } from "@/api/client"
import { useMeta, usePortfolio, usePosition } from "@/api/queries"
import type { Meta, PositionDetails } from "@/api/types"
import { checkPath, PORTFOLIO, positionPath } from "@/app/sections"
import { LoadState } from "@/components/LoadState"
import { Message } from "@/components/Message"
import { Notes } from "@/components/Notes"
import { PageSection } from "@/components/PageSection"
import { PositionAlerts } from "@/features/alerts/PositionAlerts"
import { ScannerLink } from "@/features/scanner/ScannerLink"

import { DateText } from "./DateText"
import { FigureList } from "./FigureList"
import { findPosition } from "./findPosition"
import { IndexSection } from "./IndexSection"
import { CLOSED_COLUMNS, OPEN_COLUMNS } from "./positionColumns"
import { PurchaseSection } from "./PurchaseSection"
import { SellButton } from "./record/SellButton"
import { SplitList } from "./SplitList"
import { TransactionTable } from "./TransactionTable"

/** One position with everything that was recorded about it. */
export function PositionPage() {
  const id = Number(useParams().id)
  // The key forgets the last loaded position when another one is opened.
  return Number.isSafeInteger(id) ? (
    <LoadedPosition key={id} id={id} />
  ) : (
    <NoPosition text="This address names no position." />
  )
}

function LoadedPosition({ id }: { id: number }) {
  const { data: details, error } = usePosition(id)
  const meta = useMeta()
  if (isNotFound(error)) {
    const known = details?.position.purchases ?? []
    return (
      <MovedPosition
        purchaseIds={[id, ...known.map((entry) => entry.transaction_id)]}
        wasThere={details !== undefined}
        text={error?.message ?? ""}
      />
    )
  }
  if (details && meta.data) {
    return <Details details={details} meta={meta.data} />
  }
  return (
    <LoadState
      error={error ?? meta.error}
      loadingTitle="Loading the position"
      failedTitle="The position could not be loaded"
    />
  )
}

interface MovedPositionProps {
  purchaseIds: number[]
  /** Whether it was shown just now, so that it was changed on this page. */
  wasThere: boolean
  text: string
}

/** Leads to where the purchases of a position are now, after a change of its first one. */
function MovedPosition({ purchaseIds, wasThere, text }: MovedPositionProps) {
  const { data: portfolio, isFetching } = usePortfolio()
  if (isFetching) return <Message title="Loading the position" />
  const moved = findPosition(portfolio, purchaseIds)
  if (moved) return <Navigate to={positionPath(moved.id)} replace />
  if (wasThere) return <Navigate to={PORTFOLIO.path} replace />
  return <NoPosition text={text} />
}

function NoPosition({ text }: { text: string }) {
  return (
    <Message title="No position to show">
      <p>{text}</p>
      <PortfolioLink />
    </Message>
  )
}

function PortfolioLink() {
  return (
    <Link to={PORTFOLIO.path} className="underline underline-offset-2">
      All positions
    </Link>
  )
}

function Details({ details, meta }: { details: PositionDetails; meta: Meta }) {
  const { position, movements, benchmark, currency } = details
  const { ticker, name, is_open: isOpen } = position
  const columns = isOpen ? OPEN_COLUMNS : CLOSED_COLUMNS
  // The newest first.
  const purchases = [...position.purchases].reverse()
  return (
    <article className="flex flex-col gap-6">
      <header className="flex flex-col gap-3">
        <div className="flex min-h-7 items-center gap-3">
          <h2 className="flex min-w-0 items-baseline gap-2">
            <span className="shrink-0 text-base font-semibold">
              Position in {ticker}
            </span>
            {name !== ticker && (
              <span className="truncate" title={name}>
                {name}
              </span>
            )}
            <span className="shrink-0 text-muted-foreground">
              {isOpen ? "held since " : "closed, held from "}
              <DateText date={position.opened_on} />
              {position.closed_on !== null && (
                <>
                  {" "}
                  to <DateText date={position.closed_on} />
                </>
              )}
              , {currency}
            </span>
          </h2>
          {isOpen && <SellButton position={position} />}
          <ScannerLink
            ticker={ticker}
            otherwise={
              <Link
                to={checkPath(ticker)}
                className="shrink-0 underline underline-offset-2"
              >
                Open the check
              </Link>
            }
          />
          <PortfolioLink />
        </div>
        <FigureList
          label="Figures"
          figures={columns
            .filter(({ id }) => id !== "stock")
            .map(({ id, name: heading, note, Cell }) => ({
              id,
              name: [heading(benchmark), note].filter(Boolean).join(", "),
              value: <Cell position={position} meta={meta} />,
            }))}
        />
        {position.notices.length > 0 && (
          <ul className="border-l-4 py-0.5 pl-3">
            {position.notices.map((notice) => (
              <li key={notice}>{notice}</li>
            ))}
          </ul>
        )}
      </header>

      {isOpen && <PositionAlerts ticker={ticker} />}

      <PageSection text={{ name: "Transactions" }}>
        <TransactionTable
          label="Transactions"
          transactions={movements.map(({ transaction, ...effect }) => ({
            transaction,
            effect,
          }))}
        />
      </PageSection>

      {position.splits.length > 0 && (
        <PageSection text={{ name: "Splits" }}>
          <SplitList ticker={ticker} splits={position.splits} />
        </PageSection>
      )}

      <IndexSection index={position.index} benchmark={benchmark} />

      {purchases.map((purchase, index) => (
        <PurchaseSection
          key={purchase.transaction_id}
          purchase={purchase}
          position={position}
          meta={meta}
          isFirst={index === 0}
        />
      ))}

      <Notes notes={details.notes} />
    </article>
  )
}
