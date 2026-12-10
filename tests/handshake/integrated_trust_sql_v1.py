"""Fixed SQL shared by legacy and managed trust operations."""

ENROLL_PEER = """INSERT INTO trust
(peer,revision,trusted,exhausted)
VALUES (?,1,1,0)
ON CONFLICT(peer) DO NOTHING"""

TRUST_SNAPSHOT = """SELECT revision,trusted,exhausted
FROM trust WHERE peer=?"""
