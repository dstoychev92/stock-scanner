import { useCompany } from "@/api/queries"
import type { Company, CompanyFact, Meta } from "@/api/types"
import { formatCount, formatLocalTime, formatUsd } from "@/lib/format"
import { cn } from "@/lib/utils"

interface CompanySectionProps {
  ticker: string
  meta: Meta
  /** Whether it is as wide as a page, where the texts take fewer lines than in a panel. */
  isWide?: boolean
}

/** What a company does, its sector and size, or that no profile of it is stored. */
export function CompanySection({
  ticker,
  meta,
  isWide = false,
}: CompanySectionProps) {
  const { data: company, error } = useCompany(ticker)
  const hasRoom = company ? company.is_stored : error === null
  return (
    <section
      aria-label={meta.company}
      aria-busy={!company && !error}
      className={cn(
        "flex max-w-200 shrink-0 flex-col gap-1",
        // About the height of a usual profile, so that what is below stays in place.
        hasRoom && (isWide ? "min-h-30" : "min-h-48")
      )}
    >
      <h3 className="font-semibold">{meta.company}</h3>
      {company ? (
        <Profile company={company} />
      ) : error ? (
        <p role="alert" className="text-muted-foreground">
          The company profile could not be loaded. {error.message}
        </p>
      ) : (
        <p className="text-muted-foreground">Loading the company profile…</p>
      )}
    </section>
  )
}

function Profile({ company }: { company: Company }) {
  const { summary, message, facts, website, source, fetched_at } = company
  return (
    <>
      {summary !== null && <p>{summary}</p>}
      {message !== null && <p className="text-muted-foreground">{message}</p>}
      {facts.length > 0 && (
        <dl className="flex flex-wrap gap-x-4">
          {facts.map((fact) => (
            <div key={fact.id} className="flex gap-1.5">
              <dt className="shrink-0 text-muted-foreground">{fact.name}</dt>
              <dd className="tabular-nums">{factText(fact)}</dd>
            </div>
          ))}
          {website !== null && (
            <div className="flex gap-1.5">
              <dt className="text-muted-foreground">Website</dt>
              <dd>
                <a
                  href={website}
                  target="_blank"
                  rel="noreferrer"
                  className="underline underline-offset-2"
                >
                  {website.replace(/^https?:\/\//, "").replace(/\/$/, "")}
                </a>
              </dd>
            </div>
          )}
        </dl>
      )}
      {fetched_at !== null && (
        <p className="text-xs text-muted-foreground">
          {source} Downloaded{" "}
          <time dateTime={fetched_at} className="tabular-nums">
            {formatLocalTime(fetched_at)}
          </time>
          .
        </p>
      )}
    </>
  )
}

/** The words and the number of a fact, or what stands in place of an unknown one. */
function factText({ kind, text, number, missing }: CompanyFact): string {
  const parts = [text ?? ""]
  if (number !== null) {
    parts.push(kind === "usd" ? formatUsd(number) : formatCount(number))
  }
  return missing ?? parts.filter((part) => part !== "").join(", ")
}
