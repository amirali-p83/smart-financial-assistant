/**
 * Idempotency-Key generation (docs/05-api-contract.md).
 *
 * The header is required on every financial write (transaction create/void/
 * replace, transfer, cheque create/clear/bounce/cancel/revert, debt create/
 * cancel, settlement create/void). A key is scoped to one "user intent": a
 * fresh key per form submission, but the SAME key when the network failed and
 * the user retries the identical intent (so the server returns the stored
 * result instead of duplicating the effect).
 *
 * Allowed charset: [A-Za-z0-9 . _ : -], length 8..128. crypto.randomUUID()
 * produces 36 chars of [0-9a-f-] — inside the charset — so it is valid as-is.
 */

const IDEMPOTENCY_RE = /^[A-Za-z0-9 ._: -]{8,128}$/

export function newIdempotencyKey(): string {
  const key = crypto.randomUUID()
  if (!IDEMPOTENCY_RE.test(key)) {
    // Defensive: never send a malformed key (server would 400).
    throw new Error('generated idempotency key is malformed')
  }
  return key
}

/** Validates a user-supplied key against the server charset; used only in tests. */
export function isValidIdempotencyKey(key: string): boolean {
  return IDEMPOTENCY_RE.test(key)
}
