# Validator Dispatch Security Contract v1

Status: DRAFT
Gate: G05
Stage: G05-B2
Scope: Linux host research model
Baseline: ff8d62b3f7523e64d5fc3d56e4250c84c3763426

## 1. Objective

Preserve managed resource validation integrity across
ownership, acquisition, token and cleanup operations.

This contract extends existing MRT, RR, AG and FI
research security requirements.

## 2. Trust boundary

The model covers cooperating callers, trusted runtime
components, accidental misuse and lifecycle failures.

The API is not a sandbox against arbitrary Python
execution or malicious in-process code.

## 3. Proposed security requirements

VD-001: Exact managed authority must be required.

VD-002: Resource identity must remain bound to the
correct ownership instance.

VD-003: Validation must respect resource lifecycle state.

VD-004: Token validation must preserve exact resource
and operation binding.

VD-005: Validation must respect acquisition phase
and permit restrictions.

VD-006: Cleanup validation must preserve serialized
resource lifecycle boundaries.

VD-007: Validation rejection must preserve unrelated
resource and ownership state.

VD-008: Uncertain resource effects must preserve
fail-closed ownership semantics.

VD-009: Validation must not silently downgrade managed
operations to unmanaged access.

VD-010: Existing process identity and lock ordering
requirements must remain intact.

VD-011: Successful validation must preserve legitimate
managed resource lifecycle behavior.

VD-012: Existing G01-G04 research invariants must
remain preserved.

VD-013: Successful resource cleanup must preserve
descriptor and registry integrity.

VD-014: Android production source must remain unchanged.

## 4. Verification requirements

- Review managed resource validation semantics.
- Review exact authority and resource binding.
- Review lifecycle and token validation ordering.
- Verify existing defensive regression assertions.
- Establish requirement-to-test traceability.
- Add defensive regression coverage where necessary.
- Preserve the exact 1325-test baseline inventory.
- Verify full regression and source integrity.
- Document unsupported execution boundaries.

## 5. Existing evidence

G05-A5 defensive regression:
142 tests executed successfully.

Failures: 0
Errors: 0
Skipped: 0
Parent FD snapshot: EXACT MATCH
Source integrity: PASS

G05-B1:
Four core API modules reviewed structurally.
Fifty relevant existing test methods identified.

Existing evidence does not establish complete
validator dispatch certification.

## 6. Acceptance policy

Every proposed requirement requires evidence review.

Static inventories alone do not establish runtime
security properties.

No finding is considered confirmed solely because
a potential risk has been identified.

## 7. Current gate status

G01: ACCEPTED within Linux research scope.
G02: ACCEPTED within Linux research scope.
G03: ACCEPTED within Linux research scope.
G04: ACCEPTED within Linux research scope.
G05: OPEN.
G06: OPEN.

B2: NOT ACCEPTED.
CC-009: OPEN.

Automatic orphan recovery: NOT AUTHORIZED.
Android production integration: NOT AUTHORIZED.

This draft does not authorize production use.


## 8. Dispatch policy review

Finding: G05-R01

Classification: Structural consistency observation.

The reviewed database ownership implementation
contains nine managed resource validator calls:
five class-bound calls and four instance-bound calls.

Mixed dispatch alone does not establish a security
vulnerability or an authority bypass.

### 8.1 Rejected standardization experiment

The G05-C2-B2 experiment standardized four
instance-bound validator calls.

Targeted regression results:

- Executed: 50
- Passed: 46
- Failures: 4
- Errors: 0
- Parent descriptor count: 3 to 10

Affected tests:

- AG-T04: retention reentrancy
- AG-T10: failure latch reentrancy
- AG-T11: cleanup validator reentrancy
- AG-T13: foreign cleanup state preservation

The experiment did not preserve existing test
instrumentation behavior.

The exact cause of the descriptor increase
has not been independently established.

The experiment was rejected and archived.

### 8.2 Verified rollback

The original implementation was restored.

Recovery regression results:

- Executed: 50
- Passed: 50
- Failures: 0
- Errors: 0
- Skipped: 0
- Parent descriptor snapshot: EXACT MATCH
- Core source integrity: PASS
- Android preservation: PASS

Existing tests were not modified.

### 8.3 Interim policy

Preserve the original dispatch implementation
pending requirement-level verification.

Dispatch uniformity is not an independent
security acceptance criterion.

Acceptance requires evidence of authority,
resource identity, lifecycle, token binding,
serialization and failure-state preservation.

Trusted test instrumentation does not establish
a supported production extension interface.

Arbitrary in-process Python modification remains
outside the cooperating-caller security model.

### 8.4 Finding disposition

G05-R01: OPEN FOR REQUIREMENT REVIEW.

Confirmed security vulnerability: NOT ESTABLISHED.
Rejected patch: NOT ACCEPTED.
Original implementation: PRESERVED.
Runtime certification: PENDING.

This decision does not close G05 or authorize
production integration.
