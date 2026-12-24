/** Company profiles for the tests: a full one, one with gaps and none. */

import type { Company } from "@/api/types"

export const PROFILE: Company = {
  ticker: "AAA",
  is_stored: true,
  name: "Alpha Works Inc.",
  summary: "Alpha Works builds pumps. It sells them to oil producers.",
  message: null,
  facts: [
    fact("sector", "Sector", { text: "Energy" }),
    fact("industry", "Industry", { text: "Oil equipment" }),
    fact("size", "Size by market value", {
      kind: "usd",
      text: "Very large company",
      number: 3_401_234_567_890,
    }),
    fact("country", "Country", { text: "United States" }),
    fact("employees", "Employees", { kind: "count", number: 12_345 }),
  ],
  website: "https://www.alpha.example/",
  source: "From the profile at a provider.",
  fetched_at: "2026-12-20T14:44:00Z",
}

/** Without a description, a website, a market value and the number of employees. */
export const WITH_GAPS: Company = {
  ...PROFILE,
  summary: null,
  message: "The profile has no description.",
  facts: PROFILE.facts.map((entry) =>
    entry.kind === "text"
      ? entry
      : { ...entry, text: null, number: null, missing: "Not known" }
  ),
  website: null,
}

export function noProfile(ticker: string): Company {
  return {
    ...PROFILE,
    ticker,
    is_stored: false,
    name: null,
    summary: null,
    message: "No description is stored yet.",
    facts: [],
    website: null,
    fetched_at: null,
  }
}

function fact(
  id: string,
  name: string,
  value: Partial<Company["facts"][number]>
): Company["facts"][number] {
  return {
    id,
    name,
    kind: "text",
    text: null,
    number: null,
    missing: null,
    ...value,
  }
}
