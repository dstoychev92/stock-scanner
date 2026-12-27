/**
 * From which width of the header on (not of the window: the sidebar takes a different part of it)
 * its parts have room, so that it stays on one row. They give way in this order: the market
 * sentence, the time of the scan, the date of the prices, the progress bar. After them the name of
 * the phase is cut off. Measured with the longest names and dates.
 */
export const HIDDEN_WITHOUT_ROOM = {
  idle: {
    sentence: "@max-[1000px]/header:hidden",
    scanTime: "@max-[750px]/header:hidden",
    pricesDate: "",
  },
  running: {
    sentence: "@max-[1410px]/header:hidden",
    scanTime: "@max-[1200px]/header:hidden",
    pricesDate: "@max-[1010px]/header:hidden",
  },
}

/** A screen reader is always told the progress. */
export const BAR_WITHOUT_ROOM = "@max-[850px]/header:sr-only"

/** An addition that the hint of the time repeats. */
export const TIME_ZONE_WITHOUT_ROOM = "@max-[1480px]/header:hidden"
