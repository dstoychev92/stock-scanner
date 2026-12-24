import type { NewsSource } from "@/api/types"
import { formatDate } from "@/lib/format"

import { NewsLink } from "./NewsLink"

/** The news item that a statement relies on, with where and when it appeared. */
export function NewsSourceLine({ source }: { source: NewsSource }) {
  return (
    <span className="block text-xs text-muted-foreground">
      <span className="text-foreground [&_a]:underline [&_a]:decoration-muted-foreground/60">
        <NewsLink headline={source.headline} link={source.link} />
      </span>{" "}
      {source.source} ·{" "}
      <time dateTime={source.date} className="whitespace-nowrap tabular-nums">
        {formatDate(source.date)}
      </time>
    </span>
  )
}
