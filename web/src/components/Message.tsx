import type { ReactNode } from "react"

interface MessageProps {
  title: string
  children?: ReactNode
  /** For problems: announced at once by screen readers. */
  isError?: boolean
}

/** Stands in for a page's content when there is nothing to show. */
export function Message({ title, children, isError = false }: MessageProps) {
  return (
    <section
      role={isError ? "alert" : "status"}
      className="mx-auto flex max-w-md flex-col items-start gap-2 py-16"
    >
      <h2 className="text-sm font-semibold">{title}</h2>
      {children}
    </section>
  )
}
