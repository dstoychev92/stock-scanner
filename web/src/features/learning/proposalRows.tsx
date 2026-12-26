import type { ReactNode } from "react"

import type { WeightProposal } from "@/api/types"
import { formatPartWeight } from "@/lib/format"

import type { EvidenceRow } from "./EvidenceTable"

/** The row of a proposed weight: its figures, and at the end what can be done about it. */
export function proposalRow(
  proposal: WeightProposal,
  result: ReactNode
): EvidenceRow {
  return {
    id: proposal.id,
    name: (
      <>
        <span className="font-medium">{proposal.name}</span>
        <span className="block whitespace-nowrap text-muted-foreground">
          {proposal.strategy_name}, over {proposal.horizon} sessions
        </span>
      </>
    ),
    weight: `${formatPartWeight(proposal.old_weight)} → ${formatPartWeight(proposal.new_weight)}`,
    evidence: proposal,
    result,
  }
}
