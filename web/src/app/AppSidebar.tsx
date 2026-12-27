import { PanelLeftClose, PanelLeftOpen } from "lucide-react"
import type { ReactElement } from "react"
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

/** An entry of the sidebar. Collapsed, a count stands below the icon, so that it hides nothing. */
const ENTRY =
  "relative flex w-full cursor-pointer items-center rounded-sm py-1.5 text-muted-foreground hover:text-foreground"
const EXPANDED_ENTRY = "gap-2 px-2"
const COLLAPSED_ENTRY = "flex-col gap-1"
const ACTIVE_ENTRY =
  "aria-[current=page]:bg-muted aria-[current=page]:font-medium aria-[current=page]:text-foreground"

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
        {SECTIONS.map(({ path, name, icon: Icon }) => (
          <NameTooltip key={path} name={name} isShown={isCollapsed}>
            <NavLink to={path} className={cn(entry, "shrink-0", ACTIVE_ENTRY)}>
              <Icon aria-hidden className="size-4 shrink-0" />
              <span className={cn(isCollapsed && "sr-only")}>{name}</span>
              {path === ALERTS.path && <AlertCount className={countPlace} />}
              {path === LEARNING.path && (
                <LearningCount className={countPlace} />
              )}
            </NavLink>
          </NameTooltip>
        ))}
      </nav>
      <div className="p-1.5">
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
  isShown: boolean
  /** A link or a button. It stays the same element, and keeps the focus, when `isShown` changes. */
  children: ReactElement
}

/** Shows the name of an entry beside it, where only its icon is seen. */
function NameTooltip({ name, isShown, children }: NameTooltipProps) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>{children}</TooltipTrigger>
      {isShown && <TooltipContent side="right">{name}</TooltipContent>}
    </Tooltip>
  )
}
