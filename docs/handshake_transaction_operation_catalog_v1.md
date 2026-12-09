# Managed Transaction Operation Catalog v1

Status: PROPOSED
Gate: B3
Stage: IP-002-B
Scope: Linux host research only

## 1. Purpose

Classify the existing durable store operations
for controlled managed transaction integration.

Preserve existing trust, replay and database
consistency requirements.

## 2. Operation inventory

| ID | Operation | Category |
|---|---|---|
| OP-001 | enroll | WRITE |
| OP-002 | trust_snapshot | READ |
| OP-003 | revoke | WRITE |
| OP-004 | retrust | WRITE |
| OP-005 | reserve | WRITE |
| OP-006 | replay_state | READ |
| OP-007 | pending_count | READ |
| OP-008 | integrity | DIAGNOSTIC |

## 3. Admission policy

Only predefined operations may be admitted.

WRITE operations require an authorized write
transaction.

READ operations require an authorized transaction
and compatible operation mode.

Diagnostic operations require a separately
reviewed authorization policy.

Unknown operation identifiers must be rejected.

## 4. Data handling

Validate operation arguments before execution.

Preserve the accepted input validation semantics.

Use internally controlled database operations.

Do not expose raw connections or cursors.

Return materialized results only.

## 5. Atomicity

Preserve existing transactional business rules.

Reads required by a write operation remain
within the same transaction.

Write results remain provisional until verified
transaction completion.

## 6. Failure policy

Distinguish verified operation failure from
uncertain transaction completion.

Uncertain outcomes must preserve fail-closed
ownership behavior.

No automatic transaction replay is authorized.

## 7. Compatibility

DurableStore remains an unmanaged research fixture.

Existing regression semantics must be preserved.

No automatic fallback to unmanaged access.

## 8. Remaining decisions

Exact parameter and result specifications.
Exact internal lifecycle method signatures.
Schema verification policy.
Permanent test inventory.

## 9. Acceptance boundary

Operation classification: PROPOSED.
Implementation: NOT AUTHORIZED.
Runtime verification: NOT ESTABLISHED.
Historical regression: 1337/1337 PASS.

B2: ACCEPTED WITHIN LINUX RESEARCH SCOPE.
B3: OPEN.
CC-009: OPEN.
Production: NOT AUTHORIZED.
