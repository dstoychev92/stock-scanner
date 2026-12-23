/** Short names for the generated API types. Never declare an API shape by hand. */

import type { components } from "./schema"

type Schemas = components["schemas"]

export type Meta = Schemas["MetaResponse"]
export type NamedItem = Schemas["NamedItem"]
export type FigureInfo = Schemas["FigureInfo"]
export type FigureKind = Schemas["FigureKind"]
export type TimingVariant = Schemas["TimingVariant"]
export type SignalGroup = Schemas["SignalGroup"]
export type SignalInfo = Schemas["SignalInfo"]
export type DetailKind = Schemas["DetailKind"]
export type Scan = Schemas["ScanResponse"]
export type ScanRow = Schemas["ScanRowOut"]
export type ExcludedStock = Schemas["ExcludedStockOut"]
export type Rating = Schemas["RatingOut"]
export type Market = Schemas["MarketOut"]
export type ScanStatus = Schemas["ScanStatusResponse"]
export type ChartRange = Schemas["ChartRangeInfo"]["id"]
export type Chart = Schemas["ChartResponse"]
export type Bar = Schemas["BarOut"]
export type Backtest = Schemas["BacktestResponse"]
export type Subject = Schemas["SubjectInfo"]
export type SubjectRef = Schemas["SubjectRef"]
export type Statistic = Schemas["StatisticOut"]
export type Regime = Schemas["Regime"]
export type RatingCheck = Schemas["RatingCheckOut"]
