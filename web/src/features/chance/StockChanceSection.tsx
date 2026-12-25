import { Link } from "react-router"

import { useStockChance } from "@/api/queries"
import type { ChanceReasons, Meta, StockChance } from "@/api/types"
import { CHANCE } from "@/app/sections"
import { Hint } from "@/components/Hint"
import {
  formatChance,
  formatChancePoints,
  formatChange,
  formatFeature,
  formatLocalTime,
  formatSessionDate,
} from "@/lib/format"

import { ChanceMark } from "./ChanceMark"

/** How many of the largest effects are listed in each direction. */
const SHOWN_EFFECTS = 3

interface StockChanceSectionProps {
  ticker: string
  scanDate: string
  meta: Meta
}

/** The chance of gain of a stock: evidence, so it looks unlike the ratings. */
export function StockChanceSection({
  ticker,
  scanDate,
  meta,
}: StockChanceSectionProps) {
  const { data: answer, error } = useStockChance(ticker, scanDate)
  const title = `${meta.chance.name} (evidence)`
  let content = <p>Loading the chance…</p>
  if (answer) {
    content = <Evidence answer={answer} meta={meta} />
  } else if (error) {
    content = (
      <p role="alert">The chance could not be loaded. {error.message}</p>
    )
  }
  return (
    <section
      aria-label={title}
      className="flex flex-col gap-1.5 text-xs text-muted-foreground"
    >
      <h3 className="text-[13px] font-semibold text-foreground">{title}</h3>
      {content}
    </section>
  )
}

function Evidence({ answer, meta }: { answer: StockChance; meta: Meta }) {
  const { chance, empty, evidence, reasons } = answer
  if (!chance) return <p>{empty}</p>
  const { spans, span, base, edge, name } = meta.chance
  return (
    <>
      <p>{evidence}</p>
      <table className="w-full border-t">
        <thead>
          <tr className="text-right">
            <th scope="col" className="py-1 text-left font-medium">
              {span.name}
            </th>
            <th scope="col" className="font-medium">
              {name}
            </th>
            <th scope="col" className="font-medium">
              <Hint text={base.description}>{base.name}</Hint>
            </th>
            <th scope="col" className="font-medium">
              {edge}
            </th>
            <th scope="col">
              <span className="sr-only">Check</span>
            </th>
          </tr>
        </thead>
        {chance.horizons.map((entry) => {
          const about = spans.find(({ id }) => id === entry.span)
          const own = reasons.find((reason) => reason.span === entry.span)
          return (
            <tbody key={entry.span} className="border-t">
              <tr className="text-right tabular-nums">
                <th
                  scope="row"
                  className="pt-1 text-left font-medium text-foreground"
                >
                  {about ? (
                    <Hint text={about.description}>{about.name}</Hint>
                  ) : (
                    entry.span
                  )}
                </th>
                <td>{formatChance(entry.chance)}</td>
                <td>{formatChance(entry.base)}</td>
                <td>{formatChange(entry.edge)}</td>
                <td className="text-foreground">
                  <ChanceMark confirmed={entry.confirmed} meta={meta} />
                </td>
              </tr>
              {own && (
                <tr>
                  <td colSpan={5} className="pt-0.5 pb-1.5">
                    <p>{own.sentence}</p>
                    <Effects reasons={own} meta={meta} />
                  </td>
                </tr>
              )}
            </tbody>
          )
        })}
      </table>
      <p>
        <Hint text={meta.chance.contributions.description}>
          {meta.chance.contributions.name}
        </Hint>{" "}
        is given in points, the largest effects first.
        {answer.fitted_at !== null && answer.fitted_to !== null && (
          <>
            {" "}
            The model was fitted{" "}
            <time dateTime={answer.fitted_at}>
              {formatLocalTime(answer.fitted_at)}
            </time>{" "}
            on prices up to{" "}
            <time dateTime={answer.fitted_to}>
              {formatSessionDate(answer.fitted_to)}
            </time>
            .
          </>
        )}{" "}
        <Link to={CHANCE.path} className="underline underline-offset-2">
          The model and its check
        </Link>
      </p>
    </>
  )
}

/** What raises and what lowers a chance most, in the order of the API. */
function Effects({ reasons, meta }: { reasons: ChanceReasons; meta: Meta }) {
  const list = (contributions: ChanceReasons["contributions"]) =>
    contributions
      .slice(0, SHOWN_EFFECTS)
      .map(({ feature, value, points }) => {
        const about = meta.chance.features.find(({ id }) => id === feature)
        const shown = formatFeature(value, about?.unit ?? "number")
        return `${about?.name ?? feature} (${shown}) ${formatChancePoints(points)}`
      })
      .join("; ")
  const raising = list(reasons.contributions.filter(({ points }) => points > 0))
  const lowering = list(
    reasons.contributions.filter(({ points }) => points < 0)
  )
  return (
    <>
      {raising !== "" && (
        <p>
          <span className="font-medium">Raise it:</span> {raising}
        </p>
      )}
      {lowering !== "" && (
        <p>
          <span className="font-medium">Lower it:</span> {lowering}
        </p>
      )}
    </>
  )
}
