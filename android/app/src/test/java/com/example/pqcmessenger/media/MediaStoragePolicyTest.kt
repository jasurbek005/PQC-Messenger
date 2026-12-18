package com.example.pqcmessenger.media

import org.junit.Assert.*
import org.junit.Test
import java.util.UUID

class MediaStoragePolicyTest {
    private val contact = UUID(1, 2)
    private val local = "01".repeat(32)
    private val peer = "ab".repeat(32)
    private fun scope(rev: Long = 1, dir: MediaDirection = MediaDirection.OUTGOING,
                      id: UUID = contact, remote: String = peer) =
        MediaScope(id, rev, local, remote, dir)

    @Test fun scopeStable() {
        assertEquals(scope().hash, scope().hash)
        assertEquals(64, scope().hash.length)
    }
    @Test fun scopeBindsAllFields() {
        val base = scope().hash
        assertNotEquals(base, scope(rev = 2).hash)
        assertNotEquals(base, scope(dir = MediaDirection.INCOMING).hash)
        assertNotEquals(base, scope(id = UUID(2, 1)).hash)
        assertNotEquals(base, scope(remote = "ff".repeat(32)).hash)
    }
    @Test fun contactHashIndependentOfDirectionAndRevision() {
        assertEquals(scope().contactHash, scope(rev = 2, dir = MediaDirection.INCOMING).contactHash)
        assertNotEquals(scope().contactHash, scope(id = UUID(2, 1)).contactHash)
    }
    @Test fun reservationIncludesAllCiphertextOverhead() {
        assertEquals(1 + 16 + 444 + 82, MediaStoragePolicy.reserveBytes(1))
        assertEquals(2097152 + 16 * 16 + 444 + 82, MediaStoragePolicy.reserveBytes(MediaLimits.MAX_FILE))
        assertEquals(15, MediaStoragePolicy.BUDGET / MediaStoragePolicy.reserveBytes(MediaLimits.MAX_FILE))
    }
    @Test fun finalChunkLength() {
        assertEquals(17, MediaStoragePolicy.sealedChunkLength(MediaLimits.CHUNK + 1, 1))
        assertEquals(MediaLimits.CHUNK + 16, MediaStoragePolicy.sealedChunkLength(MediaLimits.CHUNK + 1, 0))
    }
    @Test fun invalidInputsRejected() {
        listOf<() -> Unit>(
            { scope(rev = 0) }, { scope(remote = local) }, { scope(remote = "AB".repeat(32)) },
            { MediaStoragePolicy.id(ByteArray(31)) }, { MediaStoragePolicy.reserveBytes(0) },
            { MediaStoragePolicy.reserveBytes(MediaLimits.MAX_FILE + 1) },
            { MediaStoragePolicy.sealedChunkLength(1, 1) },
            { MediaStoragePolicy.validateManifest(ByteArray(445)) }
        ).forEach { action ->
            try { action(); fail("Invalid input accepted") } catch (_: IllegalArgumentException) {}
        }
    }
}
