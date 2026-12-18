package com.example.pqcmessenger.media

import androidx.test.platform.app.InstrumentationRegistry
import com.example.pqcmessenger.crypto.IdentityVault
import com.example.pqcmessenger.crypto.IdentityVault.LocalState
import org.junit.*
import org.junit.Assert.*
import java.io.ByteArrayInputStream
import java.io.File
import java.security.KeyStore
import java.util.UUID
import javax.crypto.spec.SecretKeySpec

/** Synthetic mailboxes and two real, isolated IdentityVault and SQLite instances. */
class MediaTransfersTest {
    private val ctx get() = InstrumentationRegistry.getInstrumentation().targetContext
    private val a = UUID.randomUUID()
    private val b = UUID.randomUUID()
    private val dir get() = File(ctx.cacheDir, "media-vault-test-$a")
    private lateinit var left: IdentityVault
    private lateinit var right: IdentityVault
    private lateinit var lp: IdentityVault.Pin
    private lateinit var rp: IdentityVault.Pin
    private lateinit var lj: MediaJournal
    private var leftClosed = false
    private lateinit var rj: MediaJournal
    private lateinit var sender: MediaTransfers
    private lateinit var receiver: MediaTransfers
    private fun vault(name: String) = IdentityVault(File(dir, name)) {
        SecretKeySpec(ByteArray(32) { name.first().code.toByte() }, "AES")
    }
    private fun raw(out: Boolean, fromLeft: Boolean): ByteArray {
        val key = if (out == fromLeft) 11 else 22
        return ByteArray(if (out) 64 else 96).apply { fill(key.toByte(), size - 32, size) }
    }

    @Before fun setup() {
        left = vault("left")
        right = vault("right")
        val l = left.provision()
        val r = right.provision()
        lp = left.enroll(b, r, IdentityVault.fingerprint(r))
        rp = right.enroll(a, l, IdentityVault.fingerprint(l))
        lj = AndroidMediaStorage.isolated(ctx, a)
        rj = AndroidMediaStorage.isolated(ctx, b)
        sender = MediaTransfers(left, lp, { lj }) { raw(it, true) }
        receiver = MediaTransfers(right, rp, { rj }) { raw(it, false) }
    }

    @After fun cleanup() {
        if (::lj.isInitialized && !leftClosed) lj.close()
        if (::rj.isInitialized) rj.close()
        dir.deleteRecursively()
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        for (id in listOf(a, b)) {
            android.database.sqlite.SQLiteDatabase.deleteDatabase(File(ctx.cacheDir, "media-test-$id.sqlite"))
            store.deleteEntry("pqcm_media_test_$id")
        }
    }
    private fun start(size: Int = 7) =
        sender.prepare(ByteArray(size) { 42 }.inputStream(), "image/png", "fixture.png")
    private fun denied(action: () -> Unit) {
        try { action(); fail("Expected inactive pin or invalid state") } catch (_: IllegalStateException) {}
    }
    private fun tamper(bytes: ByteArray) = bytes.copyOf().apply { this[0] = (this[0].toInt() xor 1).toByte() }
    private fun badTag(action: () -> Unit) {
        try { action(); fail("Expected tag failure") } catch (_: javax.crypto.BadPaddingException) {}
    }
    private fun block() = left.setLocalState(IdentityVault.Contact(lp, LocalState.ACTIVE), LocalState.BLOCKED)

    @Test fun roundTripAndDurableProof() {
        val id = start(MediaLimits.CHUNK + 1)
        val saved = sender.outgoing(id)
        assertEquals(0, receiver.accept(id, saved.manifest))
        receiver.append(id, 0, saved.chunks[0])
        denied { receiver.complete(id) }
        rj.close()
        rj = AndroidMediaStorage.isolated(ctx, b)
        assertEquals(1, receiver.accept(id, saved.manifest))
        receiver.append(id, 1, saved.chunks[1])
        val proof = receiver.complete(id)
        rj.close()
        rj = AndroidMediaStorage.isolated(ctx, b)
        assertArrayEquals(proof, receiver.complete(id))
        badTag { sender.confirm(id, tamper(proof)) }
        assertFalse(sender.isDelivered(id))
        sender.confirm(id, proof)
        lj.close()
        lj = AndroidMediaStorage.isolated(ctx, a)
        sender.confirm(id, proof)
        assertTrue(sender.isDelivered(id))
    }
    @Test fun tamperedDataCannotAdvance() {
        val id = start()
        val saved = sender.outgoing(id)
        badTag { receiver.accept(id, tamper(saved.manifest)) }
        assertEquals(0, receiver.accept(id, saved.manifest))
        badTag { receiver.append(id, 0, tamper(saved.chunks.single())) }
        assertEquals(0, receiver.accept(id, saved.manifest))
        denied { receiver.complete(id) }
    }
    @Test fun blockAndRevokeDenyOldHandle() {
        val id = start()
        block()
        denied { sender.outgoing(id) }
        left.setLocalState(IdentityVault.Contact(lp, LocalState.BLOCKED), LocalState.ACTIVE)
        assertEquals(1, sender.outgoing(id).chunks.size)
        left.revoke(lp)
        denied { sender.outgoing(id) }
    }
    @Test fun blockDuringProviderRead() {
        val input = object : ByteArrayInputStream(ByteArray(7)) {
            var first = true
            override fun read(b: ByteArray, off: Int, len: Int): Int {
                if (first) { first = false; block() }
                return super.read(b, off, len)
            }
        }
        denied { sender.prepare(input, "text/plain", "f.txt") }
        left.setLocalState(IdentityVault.Contact(lp, LocalState.BLOCKED), LocalState.ACTIVE)
        start()
        start()
    }
    @Test fun deletionPurgesPayloadAndPreservesId() {
        val id = start()
        left.setLocalState(IdentityVault.Contact(lp, LocalState.ACTIVE), LocalState.DELETING)
        denied { sender.outgoing(id) }
        lj.forgetContact(lp.contact)
        left.finishDeletion(lp)
        val scope = MediaScope(lp.contact, lp.revision, lp.local, lp.peer, MediaDirection.OUTGOING)
        assertEquals(MediaStage.TOMBSTONE, lj.stage(scope, id))
        denied { lj.reserveOutgoing(scope, id) }
        denied { lj.snapshot(scope, id) }
    }
    @Test fun lostTestKeyDoesNotResetDatabase() {
        lj.close()
        KeyStore.getInstance("AndroidKeyStore").apply { load(null) }.deleteEntry("pqcm_media_test_$a")
        denied { AndroidMediaStorage.isolated(ctx, a) }
        assertTrue(File(ctx.cacheDir, "media-test-$a.sqlite").exists())
        leftClosed = true
    }
}
