import type { NewsItem } from "@/api/types"
import { formatLocalTime } from "@/lib/format"

import { NewsLink } from "./NewsLink"

interface NewsItemLinesProps {
  item: Pick<NewsItem, "headline" | "link" | "source" | "published_at">
  title?: string
}

/** A news item in a list: its headline, and under it where and when it appeared. */
export function NewsItemLines({ item, title }: NewsItemLinesProps) {
  return (
    <>
      <p>
        <NewsLink headline={item.headline} link={item.link} title={title} />
      </p>
      <p className="text-xs text-muted-foreground">
        {item.source} ·{" "}
        <time dateTime={item.published_at} className="tabular-nums">
          {formatLocalTime(item.published_at)}
        </time>
      </p>
    </>
  )
}
