import { useState } from "react"

import { useNews } from "@/api/queries"
import type { Explanation, Meta, News } from "@/api/types"
import { Button } from "@/components/ui/button"
import { formatCount, formatLocalTime } from "@/lib/format"

import { ExplainedText } from "./ExplainedText"
import { NewsLink } from "./NewsLink"
import { NewsSourceLine } from "./NewsSourceLine"

interface NewsSectionProps {
  ticker: string
  meta: Meta
  explanation: Explanation | null
}

/** What the explanation says about the news of a stock, and the newest stored items. */
export function NewsSection({ ticker, meta, explanation }: NewsSectionProps) {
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
    <section aria-label="News" className="flex flex-col gap-2">
      <h3 className="font-semibold">News</h3>
      {explanation && <ExplainedNews explanation={explanation} meta={meta} />}
      {content}
    </section>
  )
}

function ExplainedNews({
  explanation,
  meta,
}: {
  explanation: Explanation
  meta: Meta
}) {
  const { summary, claims } = explanation.news
  return (
    <ExplainedText explanation={explanation} meta={meta}>
      <p>{summary}</p>
      {claims.length > 0 && (
        <ul className="list-disc pl-4">
          {claims.map(({ text, sources }, index) => (
            <li key={index}>
              {text}
              {sources.map((source, place) => (
                <NewsSourceLine key={place} source={source} />
              ))}
            </li>
          ))}
        </ul>
      )}
    </ExplainedText>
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
            <p>
              <NewsLink
                headline={item.headline}
                link={item.link}
                title={item.summary}
              />
            </p>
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
