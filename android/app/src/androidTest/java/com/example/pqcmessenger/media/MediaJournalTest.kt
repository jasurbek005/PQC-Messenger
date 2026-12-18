package com.example.pqcmessenger.media

import androidx.test.platform.app.InstrumentationRegistry
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import java.io.File
import java.util.UUID

/** Isolated disposable SQLite files; never opens real media journal or contacts. */
class MediaJournalTest {
    private lateinit var dir: File
    private lateinit var file: File
    private lateinit var journal: MediaJournal
    private val marker = byteArrayOf(12, 34)
    private val contact = UUID(1, 2)
    private val local = "01".repeat(32)
    private val peer = "02".repeat(32)
    private val outgoing = MediaScope(contact, 1, local, peer, MediaDirection.OUTGOING)
    private val incoming = MediaScope(contact, 1, local, peer, MediaDirection.INCOMING)
    private fun id(n: Int) = ByteArray(32).apply { this[0] = n.toByte() }
    private fun denied(action: () -> Unit) {
        try { action(); fail("Unexpected admission") } catch (_: IllegalStateException) {}
    }

    @Before fun setup() {
        val ctx = InstrumentationRegistry.getInstrumentation().targetContext
        dir = File(ctx.cacheDir, "media-journal-test-${UUID.randomUUID()}")
        check(dir.mkdir())
        file = File(dir, "test.sqlite")
        journal = open(true)
    }
    @After fun cleanup() {
        if (::journal.isInitialized) journal.close()
        if (::dir.isInitialized) dir.deleteRecursively()
    }
    private fun open(create: Boolean) = MediaJournal.open(file, create, marker) {
        check(it.contentEquals(marker))
    }
    private fun restart() { journal.close(); journal = open(false) }

    private fun prepare(n: Int): Pair<MediaPrepared, ByteArray> {
        val context = MediaContext(ByteArray(32) { 2 }, ByteArray(32) { 1 }, id(n))
        return MediaSender(context, ByteArray(32) { 4 }).use {
            val chunk = it.sealChunk("abc".toByteArray())
            it.finish("text/plain", "fixture.txt") to chunk
        }
    }
    private fun receive(n: Int): MediaVerified {
        val (prepared, chunk) = prepare(n)
        val ctx = MediaContext(ByteArray(32) { 2 }, ByteArray(32) { 1 }, id(n))
        return MediaReceiver(ctx, ByteArray(32) { 4 }, prepared.sealedManifest).use {
            journal.beginIncoming(incoming, id(n), it.manifest.size, prepared.sealedManifest)
            it.openChunk(0, chunk).fill(0)
            journal.appendIncoming(incoming, id(n), 0, chunk)
            it.finish()
        }
    }

    @Test fun interruptedEncodingNeverReusesId() {
        journal.reserveOutgoing(outgoing, id(1))
        restart()
        denied { journal.reserveOutgoing(outgoing, id(1)) }
        journal.reserveOutgoing(outgoing, id(2))
    }
    @Test fun storedCiphertextIsExactAfterRestart() {
        journal.reserveOutgoing(outgoing, id(1))
        val context = MediaContext(ByteArray(32) { 1 }, ByteArray(32) { 2 }, id(1))
        val (prepared, chunk) = MediaSender(context, ByteArray(32) { 4 }).use {
            val sealed = it.sealChunk("abc".toByteArray())
            it.finish("text/plain", "fixture.txt") to sealed
        }
        journal.commitOutgoing(outgoing, id(1), prepared, listOf(chunk))
        restart()
        val result = journal.snapshot(outgoing, id(1))
        assertArrayEquals(prepared.sealedManifest, result.manifest)
        assertArrayEquals(chunk, result.chunks.single())
        denied { journal.reserveOutgoing(outgoing, id(1)) }
    }
    @Test fun scopeConflictAndContactPurgeKeepTombstones() {
        journal.reserveOutgoing(outgoing, id(1))
        val other = MediaScope(contact, 2, local, peer, MediaDirection.OUTGOING)
        denied { journal.reserveOutgoing(other, id(1)) }
        journal.forgetContact(contact)
        denied { journal.reserveOutgoing(outgoing, id(1)) }
        denied { journal.snapshot(outgoing, id(1)) }
        journal.reserveOutgoing(other, id(2))
    }
    @Test fun twoUnfinishedAndQuotaRelease() {
        journal.reserveOutgoing(outgoing, id(1))
        journal.reserveOutgoing(outgoing, id(2))
        denied { journal.reserveOutgoing(outgoing, id(3)) }
        journal.discard(outgoing, id(1))
        journal.discard(outgoing, id(1))
        journal.reserveOutgoing(outgoing, id(3))
    }
    @Test fun aggregateBudgetAcrossScopes() {
        repeat(15) { n ->
            val scope = MediaScope(UUID(1, n.toLong()), 1, local, peer, MediaDirection.OUTGOING)
            journal.reserveOutgoing(scope, id(n))
        }
        val extra = MediaScope(UUID(3, 4), 1, local, peer, MediaDirection.OUTGOING)
        denied { journal.reserveOutgoing(extra, id(99)) }
        journal.discard(MediaScope(UUID(1, 0), 1, local, peer, MediaDirection.OUTGOING), id(0))
        journal.reserveOutgoing(extra, id(99))
    }
    @Test fun receiveResumeAndDuplicateConflict() {
        val (prepared, chunk) = prepare(1)
        journal.beginIncoming(incoming, id(1), 3, prepared.sealedManifest)
        val ctx = MediaContext(ByteArray(32) { 2 }, ByteArray(32) { 1 }, id(1))
        MediaReceiver(ctx, ByteArray(32) { 4 }, prepared.sealedManifest).use {
            it.openChunk(0, chunk).fill(0); it.finish()
        }
        journal.appendIncoming(incoming, id(1), 0, chunk)
        restart()
        assertEquals(1, journal.beginIncoming(incoming, id(1), 3, prepared.sealedManifest).next)
        journal.appendIncoming(incoming, id(1), 0, chunk)
        denied { journal.appendIncoming(incoming, id(1), 0, chunk.copyOf().apply { this[0] = (this[0].toInt() xor 1).toByte() }) }
        assertArrayEquals(chunk, journal.snapshot(incoming, id(1)).chunks.single())
    }
    @Test fun proofRequiresCommitAndSurvivesRestart() {
        val verified = receive(1)
        denied { journal.reserveProof(incoming, id(1)) }
        journal.commitVerified(incoming, id(1))
        journal.reserveProof(incoming, id(1))
        val proof = verified.sealReceiptAfterDurableCommit(ByteArray(32) { 5 })
        journal.persistProof(incoming, id(1), proof)
        restart()
        assertArrayEquals(proof, journal.proof(incoming, id(1)))
        denied { journal.reserveProof(incoming, id(1)) }
    }
    @Test fun ambiguousProofCannotBeRecreated() {
        receive(1)
        journal.commitVerified(incoming, id(1))
        journal.reserveProof(incoming, id(1))
        restart()
        denied { journal.reserveProof(incoming, id(1)) }
        denied { journal.persistProof(incoming, id(1), ByteArray(MediaStoragePolicy.PROOF_BYTES)) }
        assertNull(journal.proof(incoming, id(1)))
        assertEquals(1, journal.snapshot(incoming, id(1)).chunks.size)
    }
    @Test fun incompleteCannotCommit() {
        val (prepared, _) = prepare(1)
        journal.beginIncoming(incoming, id(1), 3, prepared.sealedManifest)
        denied { journal.commitVerified(incoming, id(1)) }
    }
}
