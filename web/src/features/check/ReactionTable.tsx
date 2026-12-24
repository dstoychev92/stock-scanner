import { Fragment } from "react"

import type {
  Check,
  Meta,
  Reaction,
  ReactionMove,
  ReactionStatement,
} from "@/api/types"
import {
  formatCount,
  formatDate,
  formatRatio,
  formatReturn,
  formatSessionDate,
} from "@/lib/format"
import { cn } from "@/lib/utils"

const PARTS = ["stock", "benchmark", "difference"] as const
const COLUMN_COUNT = 3 + 2 * PARTS.length
const HEADING = "py-1 pl-2 text-right font-medium"
const CELL = "py-1 pl-2 text-right tabular-nums"

interface ReactionTableProps {
  check: Check
  meta: Meta
}

/** How the price moved after the news of each session, and what is written about it. */
export function ReactionTable({ check, meta }: ReactionTableProps) {
  const texts = meta.check
  const names = {
    stock: texts.stock,
    benchmark: check.benchmark,
    difference: texts.difference,
  }
  const moves = [texts.first_day, check.following_name]
  const statements = check.written?.price_reaction ?? []
  return (
    <table
      aria-label={texts.price_reaction}
      className="w-full border-y text-xs"
    >
      <thead>
        <tr>
          <th scope="col" rowSpan={2} className="py-1 text-left font-medium">
            Session
          </th>
          <th scope="col" rowSpan={2} className={HEADING}>
            {texts.news_count}
          </th>
          {moves.map((name) => (
            <th
              key={name}
              scope="colgroup"
              colSpan={PARTS.length}
              // The line shows which columns it is over.
              className="pt-1 pl-4 font-medium"
            >
              <span className="block border-b pb-0.5">{name}</span>
            </th>
          ))}
          <th scope="col" rowSpan={2} className={cn(HEADING, "w-22")}>
            {check.volume_name}
          </th>
        </tr>
        <tr>
          {moves.flatMap((move) =>
            PARTS.map((part) => (
              <th
                key={`${move} ${part}`}
                scope="col"
                className={cn(HEADING, "font-normal text-muted-foreground")}
              >
                {names[part]}
              </th>
            ))
          )}
        </tr>
      </thead>
      <tbody>
        {check.reactions.map((reaction) => (
          <Fragment key={reaction.session}>
            <FiguresRow reaction={reaction} />
            {statements
              .filter(({ sessions }) => oldest(sessions) === reaction.session)
              .map((statement, index) => (
                <StatementRow key={index} statement={statement} />
              ))}
          </Fragment>
        ))}
      </tbody>
    </table>
  )
}

/** The newest session comes first in the table, so a statement stands under its oldest. */
function oldest(sessions: string[]): string | undefined {
  return [...sessions].sort()[0]
}

function FiguresRow({ reaction }: { reaction: Reaction }) {
  return (
    <tr className="border-t">
      <th
        scope="row"
        className="py-1 text-left font-medium whitespace-nowrap tabular-nums"
      >
        <time dateTime={reaction.session}>
          {formatSessionDate(reaction.session)}
        </time>
      </th>
      <td className={CELL}>{formatCount(reaction.news_count)}</td>
      <MoveCells move={reaction.first_day} />
      <MoveCells move={reaction.following} />
      <td className={CELL}>
        {reaction.volume_ratio === null ? (
          <span className="text-muted-foreground">
            {reaction.volume_missing}
          </span>
        ) : (
          formatRatio(reaction.volume_ratio)
        )}
      </td>
    </tr>
  )
}

/** The figures that are known, then one cell with the reason why the others are not. */
function MoveCells({ move }: { move: ReactionMove }) {
  const known = PARTS.filter((part) => move[part] !== null)
  return (
    <>
      {known.map((part) => (
        <td key={part} className={CELL}>
          {formatReturn(move[part])}
        </td>
      ))}
      {known.length < PARTS.length && (
        <td
          colSpan={PARTS.length - known.length}
          className={cn(CELL, "text-muted-foreground")}
        >
          {move.missing}
        </td>
      )}
    </>
  )
}

function StatementRow({ statement }: { statement: ReactionStatement }) {
  return (
    <tr>
      <td colSpan={COLUMN_COUNT} className="pb-1.5">
        <p className="border-l-2 border-muted-foreground/50 pl-2 text-[13px]">
          <span className="text-xs text-muted-foreground tabular-nums">
            {statement.sessions.map(formatDate).join(", ")}:
          </span>{" "}
          {statement.text}
        </p>
      </td>
    </tr>
  )
}
