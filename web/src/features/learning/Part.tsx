import type { ReactNode } from "react"

interface PartProps {
  name: string
  description?: string
  children: ReactNode
}

/** A titled part of a section. */
export function Part({ name, description, children }: PartProps) {
  return (
    <section
      aria-label={name}
      className="flex max-w-full flex-col items-start gap-1.5 pt-2"
    >
      <div>
        <h3 className="font-medium">{name}</h3>
        {description !== undefined && (
          <p className="text-muted-foreground">{description}</p>
        )}
      </div>
      {children}
    </section>
  )
}
