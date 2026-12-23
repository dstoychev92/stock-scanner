/** Short names for the generated API types. Never declare an API shape by hand. */

import type { components } from "./schema"

type Schemas = components["schemas"]

export type Meta = Schemas["MetaResponse"]
export type NamedItem = Schemas["NamedItem"]
export type FigureInfo = Schemas["FigureInfo"]
export type FigureKind = Schemas["FigureKind"]
export type TimingVariant = Schemas["TimingVariant"]
export type Scan = Schemas["ScanResponse"]
export type ScanRow = Schemas["ScanRowOut"]
export type Rating = Schemas["RatingOut"]
export type Market = Schemas["MarketOut"]
export type ScanStatus = Schemas["ScanStatusResponse"]
export type ChartRange = Schemas["ChartRangeInfo"]["id"]
export type Chart = Schemas["ChartResponse"]
