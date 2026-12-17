package com.example.pqcmessenger.crypto

import java.io.File
import java.security.GeneralSecurityException
import java.util.UUID
import java.util.concurrent.Callable
import java.util.concurrent.Executors
import javax.crypto.KeyGenerator
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

class IdentityVaultTest {
    @get:Rule val root = TemporaryFolder()

    private class Device(val dir: File) {
        val key = KeyGenerator.getInstance("AES").apply { init(256) }.generateKey()
        private var created = false
        fun open() = IdentityVault(dir) { create ->
            if (create) { check(!created); created = true }
            check(created)
            key
        }
    }

    private inline fun <reified E : Exception> reject(block: () -> Unit) {
        try { block() } catch (failure: Exception) {
            if (failure is E) return
            throw failure
        }
        throw AssertionError("Unexpected acceptance")
    }

    private fun IdentityVault.pin(id: UUID, key: ByteArray) =
        enroll(id, key, IdentityVault.fingerprint(key))

    @Test fun reopenAndExchange() {
        val a = Device(root.newFolder())
        val b = Device(root.newFolder())
        val alice = a.open().provision()
        val bob = b.open().provision()
        val id = UUID.randomUUID()
        val ap = a.open().pin(id, bob)
        val bp = b.open().pin(id, alice)
        check(a.open().publicKey().contentEquals(alice))
        check(b.open().publicKey().contentEquals(bob))
        check(a.open().snapshot(id) == ap)
        val i = a.open().start(ap)
        val r = b.open().respond(bp, i.frame) { true }
        val wait = i.accept(r.frame)
        val staged = r.accept(wait.frame)
        val keys = wait.accept(staged.m4)
        try {
            check(keys.sid.contentEquals(staged.keys.sid))
            check(keys.i2r.contentEquals(staged.keys.i2r))
            check(keys.r2i.contentEquals(staged.keys.r2i))
        } finally { keys.close(); staged.close() }
    }

    @Test fun noSilentEnrollmentOrReplacement() {
        val a = Device(root.newFolder()).open()
        val alice = a.provision()
        val bob = Device(root.newFolder()).open().provision()
        val third = Device(root.newFolder()).open().provision()
        val id = UUID.randomUUID()
        reject<IllegalStateException> { a.snapshot(id) }
        reject<IllegalArgumentException> { a.enroll(id, bob, IdentityVault.fingerprint(third)) }
        reject<IllegalArgumentException> { a.pin(id, alice) }
        val pin = a.pin(id, bob)
        reject<IllegalStateException> { a.pin(id, third) }
        reject<IllegalStateException> { a.pin(UUID.randomUUID(), bob) }
        check(a.snapshot(id) == pin)
    }

    @Test fun revokeAndRetrustDoNotRevivePendingExchange() {
        val a = Device(root.newFolder())
        val b = Device(root.newFolder())
        val alice = a.open().provision()
        val bob = b.open().provision()
        val id = UUID.randomUUID()
        val ap = a.open().pin(id, bob)
        val bp = b.open().pin(id, alice)
        val offer = a.open().start(ap)
        val reply = b.open().respond(bp, offer.frame) { true }
        val revoked = a.open().revoke(ap)
        check(a.open().revokedSnapshot(id) == revoked)
        reject<IllegalStateException> { a.open().snapshot(id) }
        reject<IllegalStateException> { a.open().start(ap) }
        reject<IllegalArgumentException> { a.open().retrust(revoked, ap.local) }
        val current = a.open().retrust(revoked, ap.peer)
        check(current.revision == 3L)
        reject<IllegalStateException> { offer.accept(reply.frame) }
        reject<IllegalStateException> { a.open().revoke(ap) }
        reply.close()
        a.open().start(current).close()
    }

    @Test fun revokedDuringReservationDiscardsReply() {
        val a = Device(root.newFolder()).open()
        val b = Device(root.newFolder()).open()
        val alice = a.provision()
        val bob = b.provision()
        val i = a.start(a.pin(UUID.randomUUID(), bob))
        val pin = b.pin(UUID.randomUUID(), alice)
        reject<IllegalStateException> {
            b.respond(pin, i.frame) { b.revoke(pin); true }
        }
        i.close()
    }

    @Test fun corruptionOrKeyLossNeverRegenerates() {
        val device = Device(root.newFolder())
        device.open().provision()
        val file = File(device.dir, "identity.v1")
        val wrong = IdentityVault(device.dir) { Device(root.newFolder()).key }
        reject<GeneralSecurityException> { wrong.publicKey() }
        val raw = file.readBytes()
        raw[raw.lastIndex] = (raw.last().toInt() xor 1).toByte()
        file.writeBytes(raw)
        reject<GeneralSecurityException> { device.open().publicKey() }
        reject<IllegalStateException> { device.open().provision() }
        check(file.delete())
        reject<IllegalStateException> { device.open().provision() }
        reject<IllegalStateException> { device.open().publicKey() }
    }

    @Test fun competingEnrollmentsHaveOneWinner() {
        val device = Device(root.newFolder())
        device.open().provision()
        val candidates = List(2) { Device(root.newFolder()).open().provision() }
        val id = UUID.randomUUID()
        val pool = Executors.newFixedThreadPool(2)
        try {
            val jobs = candidates.map { key ->
                pool.submit(Callable {
                    try { device.open().pin(id, key) } catch (_: IllegalStateException) { null }
                })
            }
            check(jobs.mapNotNull { it.get() }.single() == device.open().snapshot(id))
        } finally { pool.shutdownNow() }
    }
}
