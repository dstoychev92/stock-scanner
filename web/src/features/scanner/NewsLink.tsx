interface NewsLinkProps {
  headline: string
  /** Null if the source gave no web address: then it is only text. */
  link: string | null
  title?: string
}

/** The headline of a news item, which opens the item in a new tab. */
export function NewsLink({ headline, link, title }: NewsLinkProps) {
  if (link === null) return <span title={title}>{headline}</span>
  return (
    <a
      href={link}
      target="_blank"
      rel="noopener noreferrer"
      title={title}
      className="underline-offset-2 hover:underline"
    >
      {headline}
    </a>
  )
}
