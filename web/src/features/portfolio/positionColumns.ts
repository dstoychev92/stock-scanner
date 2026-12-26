import type { ComponentType } from "react"

import {
  BoughtCell,
  type CellProps,
  CostCell,
  DaysCell,
  IndexCell,
  InvalidationCell,
  PlanCell,
  PriceCell,
  ProceedsCell,
  RatingCell,
  RealisedCell,
  SharesCell,
  SoldCell,
  StockCell,
  TotalCostCell,
  UnrealisedCell,
  ValueCell,
} from "./PositionCells"

/** A figure of a position: a column of a table, or an entry in the head of the position. */
export interface PositionColumn {
  id: string
  /** `benchmark` is the ticker of the index. */
  name: (benchmark: string) => string
  /** A second line of the heading. */
  note?: string
  isNumber?: boolean
  Cell: ComponentType<CellProps>
}

const STOCK: PositionColumn = {
  id: "stock",
  name: () => "Stock",
  Cell: StockCell,
}
const DAYS: PositionColumn = {
  id: "days",
  name: () => "Days",
  isNumber: true,
  Cell: DaysCell,
}
const INDEX: PositionColumn = {
  id: "index",
  name: (benchmark) => `${benchmark} return`,
  note: "difference, USD",
  isNumber: true,
  Cell: IndexCell,
}

export const OPEN_COLUMNS: PositionColumn[] = [
  STOCK,
  { id: "shares", name: () => "Shares", isNumber: true, Cell: SharesCell },
  {
    id: "cost",
    name: () => "Cost",
    note: "average per share",
    isNumber: true,
    Cell: CostCell,
  },
  { id: "price", name: () => "Price", isNumber: true, Cell: PriceCell },
  { id: "value", name: () => "Value", isNumber: true, Cell: ValueCell },
  {
    id: "unrealised",
    name: () => "Unrealised",
    isNumber: true,
    Cell: UnrealisedCell,
  },
  {
    id: "realised",
    name: () => "Realised",
    note: "so far",
    isNumber: true,
    Cell: RealisedCell,
  },
  DAYS,
  INDEX,
  {
    id: "rating",
    name: () => "Rating",
    note: "at purchase → now",
    Cell: RatingCell,
  },
  {
    id: "invalidation",
    name: () => "Invalidation level",
    note: "at the purchase",
    Cell: InvalidationCell,
  },
  {
    id: "plan",
    name: () => "Plan",
    Cell: PlanCell,
  },
]

export const CLOSED_COLUMNS: PositionColumn[] = [
  STOCK,
  { id: "bought", name: () => "Bought", Cell: BoughtCell },
  { id: "sold", name: () => "Sold", Cell: SoldCell },
  DAYS,
  { id: "cost", name: () => "Cost", isNumber: true, Cell: TotalCostCell },
  {
    id: "proceeds",
    name: () => "Proceeds",
    isNumber: true,
    Cell: ProceedsCell,
  },
  {
    id: "realised",
    name: () => "Realised",
    isNumber: true,
    Cell: RealisedCell,
  },
  INDEX,
]
