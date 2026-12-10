"""Fixed SQL shared by legacy and managed trust operations."""

from enum import Enum, auto


class TrustOperation(Enum):
    ENROLL = auto()
    SNAPSHOT = auto()
    REVOKE = auto()
    RETRUST = auto()


ENROLL_PEER = """INSERT INTO trust
(peer,revision,trusted,exhausted)
VALUES (?,1,1,0)
ON CONFLICT(peer) DO NOTHING"""

TRUST_SNAPSHOT = """SELECT revision,trusted,exhausted
FROM trust WHERE peer=?"""


def update_trust(db, peer, row, *, restore, max_revision):
    """Apply the existing revoke/retrust rules inside the caller's write transaction."""
    if row is None:
        return False
    revision, trusted, exhausted = row
    if exhausted or (restore and trusted):
        return False

    if revision == max_revision:
        sql = "UPDATE trust SET trusted=0,exhausted=1 WHERE peer=?"
        parameters = (peer,)
        succeeded = not restore
    elif bool(trusted) == restore:
        return False
    else:
        if restore:
            sql = "UPDATE trust SET revision=?,trusted=1 WHERE peer=?"
        else:
            sql = "UPDATE trust SET revision=?,trusted=0 WHERE peer=?"
        parameters = (revision + 1, peer)
        succeeded = True

    cursor = db.execute(sql, parameters)
    try:
        if cursor.rowcount != 1:
            raise RuntimeError("Expected exactly one trust record to change")
    finally:
        cursor.close()
    return succeeded
