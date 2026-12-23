import { useState } from "react"

import { useNews } from "@/api/queries"
import type { Meta, News, NewsItem } from "@/api/types"
import { Button } from "@/components/ui/button"
import { formatCount, formatLocalTime } from "@/lib/format"

interface NewsSectionProps {
  ticker: string
  meta: Meta
}

/** The newest stored news of a stock. */
export function NewsSection({ ticker, meta }: NewsSectionProps) {
  const [limit, setLimit] = useState(meta.news_shown)
  const { data: news, error } = useNews(ticker, limit)
  let content = <p className="text-muted-foreground">Loading the news…</p>
  if (news) {
    content = (
      <Items
        news={news}
        meta={meta}
        onMore={() => {
          setLimit(limit + meta.news_shown)
        }}
      />
    )
  } else if (error) {
    content = (
      <p role="alert" className="text-muted-foreground">
        The news could not be loaded. {error.message}
      </p>
    )
  }
  return (
    <section aria-label="News" className="flex flex-col gap-1">
      <h3 className="font-semibold">News</h3>
      {content}
    </section>
  )
}

interface ItemsProps {
  news: News
  meta: Meta
  onMore: () => void
}

function Items({ news, meta, onMore }: ItemsProps) {
  const { items, total } = news
  if (items.length === 0) {
    return (
      <p className="text-muted-foreground">
        No news is stored for this stock. {meta.news}
      </p>
    )
  }
  return (
    <>
      <ul className="divide-y border-y">
        {items.map((item) => (
          <li
            key={`${item.published_at} ${item.link ?? item.headline}`}
            className="py-1"
          >
            <Headline item={item} />
            <p className="text-xs text-muted-foreground">
              {item.source} ·{" "}
              <time dateTime={item.published_at} className="tabular-nums">
                {formatLocalTime(item.published_at)}
              </time>
            </p>
          </li>
        ))}
      </ul>
      {items.length < total && (
        <div className="flex items-center gap-2">
          <Button size="sm" variant="outline" onClick={onMore}>
            Show more
          </Button>
          <span className="text-xs text-muted-foreground tabular-nums">
            {formatCount(items.length)} of {formatCount(total)}
          </span>
        </div>
      )}
    </>
  )
}

function Headline({ item }: { item: NewsItem }) {
  if (item.link === null) return <p title={item.summary}>{item.headline}</p>
  return (
    <a
      href={item.link}
      target="_blank"
      rel="noopener noreferrer"
      title={item.summary}
      className="underline-offset-2 hover:underline"
    >
      {item.headline}
    </a>
  )
}
