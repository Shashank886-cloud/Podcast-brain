// Plain-English labels for the codes stored in the dossier. The code itself stays
// available in hover text; the data is never changed.
const LABELS: Record<string, string> = {
  // outcomes and checks
  PASS: 'Passed', PASS_WITH_NOTES: 'Passed with notes', WARNING: 'Warning', FAIL: 'Failed',
  REVISION_REQUIRED: 'Needs revision', NOT_EVALUATED: 'Not checked', NOT_CHECKED: 'Not checked yet',
  UNTIERED: 'No tier', ERROR: 'Error',
  // workflow
  DRAFT: 'Draft', UNDER_REVIEW: 'Waiting for review', ACCEPTED: 'Accepted', REJECTED: 'Declined', ARCHIVED: 'Archived',
  APPROVED: 'Approved', APPROVED_WITH_MODIFICATIONS: 'Approved with changes', PENDING: 'Pending', REVOKED: 'Withdrawn',
  NOT_REVIEWED: 'Not reviewed', PENDING_REVIEW: 'Waiting for review', ESCALATED: 'Sent to senior reviewer',
  DONE: 'Done', IN_PROGRESS: 'In progress', BLOCKED: 'Blocked', NOT_RUN: 'Not run', RECEIVED: 'Done', DISPATCHED: 'Sent to agent', RESERVED: 'Reserved',
  ANALYZING: 'In analysis', NOT_READY: 'Not ready',
  // verification
  VERIFIED: 'Verified', PARTIALLY_VERIFIED: 'Partly verified', UNVERIFIED: 'Not verified', CONTRADICTED: 'Contradicted',
  PENDING_VERIFICATION: 'Being checked', SUPPORTS: 'Supports', CONTRADICTS: 'Contradicts', QUALIFIES: 'Qualifies',
  TIER_1: 'Top-tier source', TIER_2: 'Good source', TIER_3: 'Weaker source',
  // timestamps and source checks
  PROVISIONAL: 'Approx. time', UNAVAILABLE: 'No time', NOT_APPLICABLE: 'Not needed', NEEDS_MEDIA_CHECK: 'Check against audio',
  CONFIRMED: 'Confirmed',
  // severities
  LOW: 'Low', MEDIUM: 'Medium', HIGH: 'High', CRITICAL: 'Critical',
  // QC stages and types
  INITIAL: 'First QC', REVISION: 'Re-check after revision',
  STRUCTURAL_VALIDITY: 'Structure', SOURCE_INTEGRITY: 'Faithful to source', QUOTE_INTEGRITY: 'Quotes accurate',
  LANGUAGE_INTEGRITY: 'Language', CONTEXT_INTEGRITY: 'Context kept', CLAIM_REGISTRATION: 'Claims registered',
  FACTUAL_ACCURACY: 'Factual accuracy', SENSITIVITY_HANDLING: 'Sensitive material', SCORING_VALIDITY: 'Score check',
  EVALUATION_SUMMARY: 'Overall result', ATTRIBUTION: 'Attribution', EDITORIAL_QUALITY: 'Editorial quality',
  // gates
  MISREPRESENTATION: 'No misrepresentation', CLAIM_UNRESOLVED: 'Claims resolved', CLAIM_UNREGISTERED: 'All claims registered',
  ATTRIBUTION_MISSING: 'Speaker credited', SENSITIVITY_UNRESOLVED: 'Sensitive points resolved', CONTEXT_MISSING: 'Context present',
  INTEGRITY_FLOOR: 'Minimum integrity score', TIMESTAMP_UNREADY: 'Timestamps usable', APPROVAL_MISSING: 'Required approvals',
  // approvals
  EDITORIAL: 'Editorial', PRODUCTION: 'Production', PUBLICATION: 'Publication', SENSITIVE_CONTENT: 'Sensitive content',
  FACTUAL_VERIFICATION: 'Fact-check sign-off',
  // formats and record types
  REEL: 'Reel', CAROUSEL: 'Carousel', COMPILATION: 'Compilation', QUOTE: 'Quote card', QUOTE_VERSION: 'Quote card',
  DISTRIBUTION: 'Distribution post', CONTENT_OPPORTUNITY: 'Opportunity', SENSITIVITY_FLAG: 'Sensitivity flag',
  // quote versions and presentation
  ORIGINAL: 'Original words', TRANSLATED: 'Translated', ADAPTED: 'Adapted', ATTRIBUTED: 'Credited to speaker',
  // cuts and slides
  HOOK: 'Hook', SETUP: 'Setup', CONTEXT: 'Context', EXPLANATION: 'Explanation', PAYOFF: 'Payoff', EXAMPLE: 'Example',
  CTA: 'Call to action', RECAP: 'Recap', TRANSITION: 'Transition', CLOSE: 'Close',
  // languages and roles
  HINGLISH: 'Hinglish', HINDI: 'Hindi', ENGLISH: 'English', HOST: 'host', GUEST: 'guest', TRANSCRIPT: 'Transcript only',
  // task types
  DISCOVERY: 'Discovery', REEL_DEVELOPMENT: 'Reel development', CAROUSEL_DEVELOPMENT: 'Carousel development',
  COMPILATION_DEVELOPMENT: 'Compilation development', QUOTE_DEVELOPMENT: 'Quote card development',
}

/** Plain label for a stored code. Unknown codes are softened, never hidden. */
export function plain(code?: string | null): string {
  if (code == null || code === '') return '—'
  if (LABELS[code]) return LABELS[code]
  if (/^[A-Z0-9_]+$/.test(code)) {
    const s = code.toLowerCase().replace(/_/g, ' ')
    return s.charAt(0).toUpperCase() + s.slice(1)
  }
  return code
}

/** Free text that starts with a code (e.g. "REVISION (after …)") gets its code softened too. */
export function plainLead(text?: string | null): string {
  if (!text) return '—'
  const m = text.match(/^([A-Z][A-Z0-9_]+)(.*)$/s)
  return m ? plain(m[1]) + m[2] : text
}
