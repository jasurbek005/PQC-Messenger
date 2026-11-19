
# PQC Messenger — Threat Model

Version: 0.1
Status: Draft
Methodology: STRIDE

## 1. Security Objectives

- Protect message confidentiality.
- Protect message integrity.
- Authenticate communication participants.
- Protect private cryptographic keys.
- Minimize metadata disclosure.
- Limit damage after device compromise.
- Maintain service availability.

## 2. Protected Assets

A-01: Identity private keys
A-02: Session encryption keys
A-03: Plaintext messages
A-04: Images, videos and voice messages
A-05: Contact information
A-06: Local message database
A-07: Encrypted backups and recovery secrets
A-08: Device registration credentials
A-09: User metadata and IP addresses

## 3. Threat Actors

TA-01: Passive network observer
TA-02: Active network attacker
TA-03: Compromised backend server
TA-04: Malicious registered user
TA-05: Attacker with physical device access
TA-06: Malware on an Android device
TA-07: Supply chain attacker

## 4. Trust Boundaries

TB-01: Android client to backend
TB-02: Backend to key directory
TB-03: Android client to media storage
TB-04: Android client to WebRTC/TURN
TB-05: Application to Android OS

## 5. STRIDE Threat Analysis

### T-01: Identity Spoofing

Category: Spoofing
Risk: Critical

Attack:
An attacker impersonates a legitimate contact
by replacing identity key information.

Mitigations:
- Authenticated identity keys
- Out-of-band QR verification
- Identity key change warnings
- Key transparency in future versions

### T-02: Message Modification

Category: Tampering
Risk: Critical

Attack:
An attacker modifies encrypted messages
during transmission.

Mitigations:
- Authenticated encryption
- Associated data validation
- Session authentication

### T-03: Replay Attack

Category: Tampering
Risk: High

Attack:
An attacker resends a previously captured message.

Mitigations:
- Message identifiers
- Replay detection
- Session state validation
- Persistent replay protection

### T-04: Server Data Exposure

Category: Information Disclosure
Risk: Critical

Attack:
An attacker compromises the backend database.

Mitigations:
- End-to-end encryption
- No plaintext message storage
- No private key storage on server
- Data retention limits

Residual Risk:
Routing metadata may still be exposed.

### T-05: Device Compromise

Category: Information Disclosure
Risk: Critical

Attack:
Malware or physical access exposes local secrets.

Mitigations:
- Android Keystore
- Encrypted local database
- Application lock
- Device revocation

Residual Risk:
A fully compromised device may expose plaintext.

### T-06: Denial of Service

Category: Denial of Service
Risk: High

Attack:
An attacker floods backend endpoints
or message queues.

Mitigations:
- Rate limiting
- Resource quotas
- Connection limits
- Monitoring

### T-07: Unauthorized Device Linking

Category: Elevation of Privilege
Risk: Critical

Attack:
An attacker links an unauthorized device
to a legitimate account.

Mitigations:
- Authenticated device linking
- Existing-device approval
- Device list verification
- Device revocation

### T-08: Metadata Leakage

Category: Information Disclosure
Risk: High

Attack:
An observer learns who communicates,
when and from which network.

Mitigations:
- Metadata minimization
- Short retention periods
- Privacy-preserving delivery research
- Optional proxy/Tor support

Residual Risk:
Transport metadata cannot be fully eliminated.

### T-09: Malicious Update

Category: Elevation of Privilege
Risk: Critical

Attack:
An attacker distributes a modified application.

Mitigations:
- Signed releases
- Dependency auditing
- Build integrity verification
- Reproducible builds where feasible

### T-10: Call Privacy Leakage

Category: Information Disclosure
Risk: High

Attack:
A call exposes IP addresses or media content.

Mitigations:
- Authenticated media encryption
- TURN-only privacy mode
- Secure signaling
- Call security testing

## 6. Security Assumptions

- Endpoints may become compromised.
- The network is untrusted.
- Backend infrastructure may be compromised.
- Cryptographic libraries may contain vulnerabilities.
- Security depends on correct implementation.

## 7. Residual Risks

- Endpoint malware
- Traffic analysis
- Denial of service
- User verification mistakes
- Software supply chain vulnerabilities

## 8. Testing Requirements

TEST-01: Identity substitution detection
TEST-02: Ciphertext modification rejection
TEST-03: Replay attack rejection
TEST-04: Unauthorized device linking rejection
TEST-05: Server database compromise simulation
TEST-06: Network interruption recovery
TEST-07: Media encryption verification
TEST-08: Dependency vulnerability scanning

## 9. Review Policy

Review the threat model when:

- A new feature is introduced.
- A cryptographic protocol changes.
- Server architecture changes.
- A new vulnerability is discovered.
- A security test fails.
