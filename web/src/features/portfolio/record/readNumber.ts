// A sign is let through: the API says why a number below zero cannot be.
const NUMBER = /^-?(\d+([.,]\d*)?|[.,]\d+)$/

/**
 * A typed number as the API takes it; null if it is none. A comma is a decimal point: with more
 * than one of either, or a mix of them, nobody can tell what is meant.
 */
export function readNumber(text: string): string | null {
  const typed = text.trim()
  return NUMBER.test(typed) ? typed.replace(",", ".") : null
}
