import { Info, PanelLeftClose, PanelLeftOpen } from "lucide-react"
import { type ReactElement, useRef } from "react"
import { NavLink } from "react-router"

import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip"
import { cn } from "@/lib/utils"

import { AlertCount } from "./AlertCount"
import { LearningCount } from "./LearningCount"
import { ALERTS, LEARNING, SECTIONS } from "./sections"
import { useSidebar } from "./useSidebar"

const EXPANDED_WIDTH = "w-44"
const COLLAPSED_WIDTH = "w-12"
const TOOLTIP_WIDTH = "max-w-72"

/** The row of an entry. The whole of it is marked while its section is open. */
const ROW =
  "flex w-full shrink-0 items-center rounded-sm has-aria-[current=page]:bg-muted"
/** A link or a button. Collapsed, a count stands below the icon, so that it hides nothing. */
const ENTRY =
  "relative flex min-w-0 flex-1 cursor-pointer items-center rounded-sm py-1.5 text-muted-foreground hover:text-foreground aria-[current=page]:font-medium aria-[current=page]:text-foreground"
const EXPANDED_ENTRY = "gap-2 px-2"
const COLLAPSED_ENTRY = "flex-col gap-1"

/** The navigation at the left edge of every page. It can be collapsed to a strip of icons. */
export function AppSidebar() {
  const { isCollapsed, toggle } = useSidebar()
  const entry = cn(ENTRY, isCollapsed ? COLLAPSED_ENTRY : EXPANDED_ENTRY)
  const countPlace = isCollapsed ? undefined : "ml-auto"
  const ToggleIcon = isCollapsed ? PanelLeftOpen : PanelLeftClose
  const toggleLabel = `${isCollapsed ? "Expand" : "Collapse"} the navigation`
  return (
    <div
      className={cn(
        "flex shrink-0 flex-col border-r text-sm",
        isCollapsed ? COLLAPSED_WIDTH : EXPANDED_WIDTH
      )}
    >
      {/* As high as the header beside it. */}
      <div className="relative flex h-10 shrink-0 items-center px-4">
        <h1 className={cn("font-semibold", isCollapsed && "sr-only")}>
          Stock scanner
        </h1>
      </div>
      <nav
        aria-label="Sections"
        className="flex min-h-0 flex-1 flex-col gap-0.5 overflow-y-auto p-1.5"
      >
        {SECTIONS.map(({ path, name, description, icon: Icon }) => (
          <div key={path} className={ROW}>
            <NameTooltip
              name={name}
              description={description}
              isShown={isCollapsed}
            >
              <NavLink to={path} className={entry}>
                <Icon aria-hidden className="size-4 shrink-0" />
                <span className={cn(isCollapsed && "sr-only")}>{name}</span>
                {path === ALERTS.path && <AlertCount className={countPlace} />}
                {path === LEARNING.path && (
                  <LearningCount className={countPlace} />
                )}
              </NavLink>
            </NameTooltip>
            {!isCollapsed && (
              <SectionInfo name={name} description={description} />
            )}
          </div>
        ))}
      </nav>
      <div className="flex p-1.5">
        <NameTooltip name={toggleLabel} isShown={isCollapsed}>
          <button
            type="button"
            aria-label={toggleLabel}
            aria-expanded={!isCollapsed}
            className={entry}
            onClick={toggle}
          >
            <ToggleIcon aria-hidden className="size-4 shrink-0" />
            {!isCollapsed && "Collapse"}
          </button>
        </NameTooltip>
      </div>
    </div>
  )
}

interface NameTooltipProps {
  name: string
  description?: string
  isShown: boolean
  /** A link or a button. It stays the same element, and keeps the focus, when `isShown` changes. */
  children: ReactElement
}

/** Shows the name of an entry, and what it is for, beside it where only its icon is seen. */
function NameTooltip({
  name,
  description,
  isShown,
  children,
}: NameTooltipProps) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>{children}</TooltipTrigger>
      {isShown && (
        <TooltipContent
          side="right"
          className={cn(TOOLTIP_WIDTH, "flex-col items-start gap-0.5")}
        >
          <span className="font-medium">{name}</span>
          {description && <span>{description}</span>}
        </TooltipContent>
      )}
    </Tooltip>
  )
}

/** Without it a click would close the tooltip that the mouse has just opened. */
function keepOpen(event: { preventDefault: () => void }) {
  event.preventDefault()
}

/** An icon at the end of an entry. Its tooltip says what the section is for. */
function SectionInfo({
  name,
  description,
}: {
  name: string
  description: string
}) {
  const icon = useRef<HTMLButtonElement>(null)
  return (
    <Tooltip>
      <TooltipTrigger
        ref={icon}
        type="button"
        aria-label={`About ${name}`}
        className="shrink-0 cursor-help rounded-sm p-1.5 text-muted-foreground hover:text-foreground focus-visible:text-foreground"
        onPointerDown={keepOpen}
        onClick={keepOpen}
      >
        <Info aria-hidden className="size-3.5" />
      </TooltipTrigger>
      <TooltipContent
        side="right"
        className={TOOLTIP_WIDTH}
        onPointerDownOutside={(event) => {
          // The icon itself is outside of its tooltip.
          if (icon.current?.contains(event.target as Node)) keepOpen(event)
        }}
      >
        {description}
      </TooltipContent>
    </Tooltip>
  )
}
