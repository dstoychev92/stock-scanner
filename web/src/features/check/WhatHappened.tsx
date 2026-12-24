import { useState } from "react"

import type { Check, Meta } from "@/api/types"
import { Button } from "@/components/ui/button"
import { NewsItemLines } from "@/features/scanner/NewsItemLines"
import { NewsSourceLine } from "@/features/scanner/NewsSourceLine"
import { formatCount, formatSessionDate } from "@/lib/format"

interface WhatHappenedProps {
  check: Check
  meta: Meta
}

/** The news by topic, and all items by session: open at once if there are no topics. */
export function WhatHappened({ check, meta }: WhatHappenedProps) {
  const { news, written } = check
  const topics = written?.what_happened ?? []
  const hasTopics = topics.length > 0
  const [isOpen, setIsOpen] = useState(false)
  const count = `${formatCount(news.length)} news ${news.length === 1 ? "item" : "items"}`
  return (
    <section
      aria-label={meta.check.what_happened}
      className="flex flex-col gap-2"
    >
      <h3 className="font-semibold">{meta.check.what_happened}</h3>
      {written && <p>{written.explanation.news.summary}</p>}
      {hasTopics && (
        <ul className="flex flex-col gap-2">
          {topics.map(({ title, text, sources }, index) => (
            <li key={index}>
              <h4 className="font-medium">{title}</h4>
              <p>{text}</p>
              {sources.map((source, place) => (
                <NewsSourceLine key={place} source={source} />
              ))}
            </li>
          ))}
        </ul>
      )}
      {news.length === 0 && (
        <p className="text-muted-foreground">{meta.check.no_news}</p>
      )}
      {news.length > 0 && hasTopics && (
        <Button
          size="sm"
          variant="outline"
          className="self-start"
          aria-expanded={isOpen}
          onClick={() => {
            setIsOpen(!isOpen)
          }}
        >
          {isOpen ? "Hide the list by session" : `Show all ${count} by session`}
        </Button>
      )}
      {news.length > 0 && (isOpen || !hasTopics) && <NewsList check={check} />}
    </section>
  )
}

/** All items that the check uses, under the session that they belong to. */
function NewsList({ check }: { check: Check }) {
  return (
    <>
      {check.news_left_out !== null && (
        <p className="text-xs text-muted-foreground">{check.news_left_out}</p>
      )}
      {check.reactions.map(({ session, news_count: total }) => {
        const items = check.news.filter((item) => item.session === session)
        return (
          <div key={session}>
            <h4 className="font-medium tabular-nums">
              <time dateTime={session}>{formatSessionDate(session)}</time>{" "}
              <span className="font-normal text-muted-foreground">
                {formatCount(items.length)} of {formatCount(total)}
              </span>
            </h4>
            <ul className="divide-y border-y">
              {items.map((item) => (
                <li key={item.id} className="py-1">
                  <NewsItemLines item={item} />
                </li>
              ))}
            </ul>
          </div>
        )
      })}
    </>
  )
}
