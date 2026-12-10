"""Fixed SQL shared by legacy and managed trust enrollment."""

ENROLL_PEER = """INSERT INTO trust
(peer,revision,trusted,exhausted)
VALUES (?,1,1,0)
ON CONFLICT(peer) DO NOTHING"""
