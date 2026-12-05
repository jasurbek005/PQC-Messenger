# Managed Resource Retention Contract v1

Status: DRAFT
Stage: F10-D5F2D4-B2-R2E2B
Scope: Linux host research
Baseline: de23cdf0d60681c4459a4923bbc3971d9d3266ec

## 1. Objective

Prevent managed SQLite connection wrappers and their
known resources from being collected while ownership
or cleanup obligations remain outstanding.

Retention is not proof of resource closure.

## 2. Authority boundary

RR-001: Managed resources must be retained by an
authority-controlled owner-scoped registry.

RR-002: Registry entries must hold strong references.

RR-003: Retention must be established before connection
token acquisition and SQLite resource creation.

RR-004: Registry mutations require exact managed authority
and exact resource identity.

RR-005: Standalone ownership must not silently acquire
managed resource privileges.

## 3. Lifecycle

NEW:
No resource retention obligation.

OPENING:
Strong retention required before resource acquisition.

OPEN:
Strong retention required throughout resource lifetime.

CLOSING:
Retention preserved during serialized cleanup.

CLEANUP_FAILED:
Retention preserved without automatic retry or reset.

CLOSED:
Retention may be removed only after verified cleanup.

## 4. Release conditions

RR-006: Ownership release requires both zero active
operation tokens and an empty managed resource registry.

RR-007: Successful SQLite closure must precede token
retirement and resource retention release.

RR-008: Cleanup failure must preserve retention and
prevent new managed admission and ownership release.

RR-009: Retention release and cleanup completion must
be serialized against ownership release.

RR-010: No destructor-based automatic cleanup.

## 5. Fork boundary

RR-011: Managed resource access from an inherited
process must be rejected before inherited mutex access.

RR-012: Supported Python fork boundaries must have no
retained managed SQLite resources.

RR-013: Fork with retained managed resources is outside
the supported execution contract.

A detected unsupported child must fail closed without
explicitly unlocking parent ownership or attempting
inherited SQLite cleanup.

RR-014: Native fork, concurrent fork and lifecycle
operations, inherited SQLite use, and arbitrary
descriptor duplication remain unsupported.

## 6. Failure uncertainty

RR-015: Missing external references are not evidence
of successful resource cleanup.

RR-016: Zero active tokens alone are not evidence
of resource quiescence.

RR-017: Uncertain acquisition or cleanup must not
silently remove retention obligations.

RR-018: Arbitrary asynchronous interruption requires
a separately reviewed failure contract.

## 7. Verification requirements

- Active wrapper retention after external reference loss.
- Active resource retention after garbage collection.
- Failed cleanup wrapper and resource retention.
- Successful cleanup permits garbage collection.
- Ownership release blocked with retained resources.
- Missing and incorrect authority rejected.
- Foreign resource identity rejected.
- Duplicate registration handled without unsafe mutation.
- Reentrant ownership release rejected.
- Concurrent ownership release serialized.
- Existing supported fork isolation remains valid.
- Unsupported active-resource fork fails closed.
- No new SQLite or ownership descriptor leaks on
  successful cleanup paths.

## 8. Security limitations

This is a cooperating-caller API boundary, not a
sandbox against arbitrary Python execution.

Retention does not provide a complete managed runtime,
transaction tracking, coordinator integration, or
worker quiescence verification.

CC-009 remains OPEN.

Automatic orphan recovery remains NOT AUTHORIZED.

Production Android integration remains BLOCKED.
