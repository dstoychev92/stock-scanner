import type { ReactNode } from "react"

/** A part of a reference page: its name, what it is about, and its content. */
export function PageSection({
  text: { name, description },
  about,
  children,
}: {
  text: { name: string; description?: string }
  /** Which of its figures are shown. */
  about?: string
  children: ReactNode
}) {
  return (
    <section aria-label={name} className="flex flex-col items-start gap-2">
      <div>
        <h2 className="text-sm font-semibold">
          {name}
          {about !== undefined && (
            <span className="font-normal text-muted-foreground">, {about}</span>
          )}
        </h2>
        {description !== undefined && (
          <p className="text-muted-foreground">{description}</p>
        )}
      </div>
      {children}
    </section>
  )
}
