import { type ReactNode, useId } from "react"

/** What an input needs to belong to its label and to the lines below it. */
export interface FieldProps {
  id: string
  "aria-describedby": string | undefined
  "aria-invalid": boolean | undefined
}

interface FormFieldProps {
  label: string
  /** Below the input. */
  hint?: ReactNode
  /** What is wrong with the typed value. */
  problem?: string | undefined
  children: (props: FieldProps) => ReactNode
}

/** One line of a form: the label on the left, the input and what belongs to it on the right. */
export function FormField({ label, hint, problem, children }: FormFieldProps) {
  const id = useId()
  const isExplained = problem !== undefined || hint != null
  return (
    <div className="grid grid-cols-[8.5rem_minmax(0,1fr)] gap-x-3">
      <label htmlFor={id} className="py-1 text-muted-foreground">
        {label}
      </label>
      <div className="flex flex-col gap-0.5">
        {children({
          id,
          "aria-describedby": isExplained ? `${id}-hint` : undefined,
          "aria-invalid": problem === undefined ? undefined : true,
        })}
        {isExplained && (
          <div id={`${id}-hint`} className="text-xs text-muted-foreground">
            {problem !== undefined && (
              <p className="text-destructive">{problem}</p>
            )}
            {hint}
          </div>
        )}
      </div>
    </div>
  )
}
