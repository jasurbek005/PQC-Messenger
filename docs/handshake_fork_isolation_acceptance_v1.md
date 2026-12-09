# Fork Isolation Acceptance Record v1

Date: 2026-12-09
Gate: G04
Stage: G04-C6-B
Decision: ACCEPTED within Linux research scope

## 1. Scope

Controlled Python fork at supported quiescent boundaries.

Selected non-quiescent lifecycle callback boundaries
are verified for fail-closed rejection.

This acceptance is not production certification.

## 2. Baselines

G03 accepted baseline:
289a911ec7fee244ac0ad2bec47235a33084f9ad

G04 correction:
254a693a029055cb9fe26b90d24a418c4f5f89f5

## 3. Requirement traceability

| Requirement | Evidence | Result |
|---|---|---|
| FI-001 | Fork isolation regression | PASS |
| FI-002 | Process descriptor closure | PASS |
| FI-003 | Database descriptor closure | PASS |
| FI-004 | Parent ownership preservation | PASS |
| FI-005 | Inherited authority rejection | PASS |
| FI-006 | Inherited admission rejection | PASS |
| FI-007 | Registry mutex replacement | PASS |
| FI-008 | Hardened weak/strong registry reset | PASS |
| FI-009 | Independent child ownership | PASS |
| FI-010 | Independent process exclusion | PASS |
| FI-011 | Descriptor number reuse | PASS |
| FI-012 | Exec inheritance protection | PASS |
| FI-013 | Multiple inherited owners | PASS |
| FI-014 | Active managed resource rejection | PASS |
| FI-015 | Six acquisition runtime boundaries | PASS |
| FI-016 | Four normal cleanup boundaries | PASS |
| FI-017 | Four acquisition failure cleanup boundaries | PASS |
| FI-018 | Sticky failure and exact FAILED phase | PASS |
| FI-019 | Parent lifecycle and resource preservation | PASS |
| FI-020 | Research scope and Android isolation | PASS |

Results apply only to the verified research boundaries.

## 4. Regression evidence

Baseline tests preserved: 1295/1295
New permanent tests: 30
Final discovered tests: 1325
Final executed tests: 1325
Final passed tests: 1325
Failures: 0
Errors: 0
Skipped: 0
Expected failures: 0
Unexpected successes: 0
Execution time: 51.688 seconds

Exact inventory: PASS
Source integrity: PASS
Source files verified: 104
Parent FD snapshot: EXACT MATCH
Android preservation: PASS

Normalized inventory SHA-256:
2b503b126697c75eef96bc0f74cb599b80a0da7bdb9671ba01f0fffeec482f92

## 5. G04-F01 disposition

Post-retention normal cleanup policy gap:
corrected and runtime-verified.

Permanent normal and acquisition failure cleanup
regressions pass at the post-retention boundary.

Parent ownership corruption was not observed.
An authority bypass was not established.

Synthetic negative control confirms child-status
assertion sensitivity only.

Source-mutation sensitivity has not been verified.
Unqualified mutation-based finding closure is not claimed.

## 6. Verification limitations

- Concurrent fork and lifecycle operations unsupported.
- Native fork unsupported.
- Duplicated ownership descriptors unsupported.
- Arbitrary instruction-level interruption unsupported.
- Individual fatal-child descriptor closure not certified.
- Synthetic negative control is not a source mutation test.
- Automatic orphan recovery not authorized.
- Production Android integration not authorized.
- Acquisition snapshots do not compare every internal map
  or every cleanup guard at every acquisition boundary.

## 7. Gate decisions

G01: ACCEPTED within Linux research scope.
G02: ACCEPTED within Linux research scope.
G03: ACCEPTED within Linux research scope.
G04: ACCEPTED within Linux research scope.
G05: OPEN.
G06: OPEN.

B2: NOT ACCEPTED.
CC-009: OPEN.

Production use: NOT AUTHORIZED.

## 8. Evidence hashes

- pqc-g04-c5a-full-regression.txt: `bab8da91af7c44f82fcad6f7d5da836b95b661477c3cf6d4aa83fe06e94ece4a`
- pqc-g04-c5b-baseline-verification.txt: `405da2a95fb1c1626487a8359cb96be363fdc22c04ffbfac9d8827286d122045`
- pqc-g04-c5c-negative-control.txt: `22f8cb8ac93d270eb91610a43a72117895bdb28dff7c92442375a1cbcae3f802`
- pqc-g04-c5d-final-traceability.txt: `16214771ff060adba347950505e053c46483b44447c9274e4b1d15f6b3bd3125`
- pqc-g04-c5f-registry-hardening.txt: `76690a7748a9dbf142ae4945c9f59eca840d661dafe19090fa47ad369370fd76`
- pqc-g04-c6a-final-acceptance.txt: `b6807efb536d1da980c2f77c8cf5ab97a27743723ecd7006f09c0ba20295c255`

## 9. Final permanent test hashes

- test_integrated_fork_registry_v1.py: `df9476d1e4fb32fecd4688de4b6449005f590fb7cceef708ec830fb9b74461a3`
- test_integrated_fork_acquisition_v1.py: `73f7375d6bcde6fcca82d6adef5c6cddc2afe32c31ae071e5d1cbaadbb4829a8`
- test_integrated_fork_cleanup_v1.py: `c73742a32f07d752edf507b0c2195d90687fdf3345887e66f7b0708a0f2816a8`
- test_integrated_fork_failed_phase_v1.py: `64a5a465fc59a8b2b0830e8fe9a8a36fa85453c655e89471fe078c7ae47dafe2`
