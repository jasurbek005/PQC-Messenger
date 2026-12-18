package com.example.pqcmessenger.crypto

import java.io.DataInputStream
import java.io.File
import java.io.FileOutputStream
import java.io.RandomAccessFile
import java.nio.ByteBuffer
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.UUID
import javax.crypto.Cipher
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/** Worker-thread API. One encrypted device identity and one pin per peer UUID. */
internal class IdentityVault(
    private val directory: File,
    private val wrappingKey: (create: Boolean) -> SecretKey
) {
    companion object {
        private val lock = Any()
        private const val MAX_PEERS = 512
        private const val ENTRY = 16 + 8 + 1 + HybridIdentity.PUBLIC_KEY_SIZE
        private const val HEADER = HybridIdentity.PRIVATE_SEED_SIZE + 4
        private const val OVERHEAD = 12 + 16
        private val domain = "PQC-Messenger/IdentityVault/v1".toByteArray()

        fun fingerprint(encoded: ByteArray): String {
            require(encoded.size == HybridIdentity.PUBLIC_KEY_SIZE)
            return MessageDigest.getInstance("SHA-256").digest(encoded)
                .joinToString("") { "%02x".format(it.toInt() and 255) }
        }
    }

    data class Pin internal constructor(
        val contact: UUID, val local: String, val peer: String, val revision: Long
    )

    // Local pauses do not undo a trust revocation or change history bindings.
    enum class LocalState(val wire: Int) { REVOKED(0), ACTIVE(1), BLOCKED(2), DELETING(3) }
    data class Contact(val pin: Pin, val state: LocalState)
    private class Entry(val encoded: ByteArray, val revision: Long, val state: LocalState) {
        val trusted get() = state == LocalState.ACTIVE
    }
    private val file = File(directory, "identity.v1")
    private val temp = File(directory, "identity.new")
    private val crypto = HybridIdentity()

    private fun <T> exclusive(action: () -> T): T = synchronized(lock) {
        check(directory.isDirectory || directory.mkdirs() || directory.isDirectory)
        RandomAccessFile(File(directory, "identity.lock"), "rw").use { handle ->
            val held = handle.channel.lock()
            try { action() } finally { held.release() }
        }
    }

    private fun read(key: SecretKey): ByteArray {
        val size = file.length()
        require(size in (HEADER + OVERHEAD).toLong()..(HEADER + OVERHEAD + MAX_PEERS * ENTRY).toLong())
        val encrypted = ByteArray(size.toInt())
        DataInputStream(file.inputStream()).use {
            it.readFully(encrypted)
            check(it.read() == -1)
        }
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, key, GCMParameterSpec(128, encrypted, 0, 12))
        cipher.updateAAD(domain)
        return cipher.doFinal(encrypted, 12, encrypted.size - 12)
    }

    private fun write(key: SecretKey, plain: ByteArray) {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, key)
        cipher.updateAAD(domain)
        check(cipher.iv.size == 12)
        val bytes = cipher.iv + cipher.doFinal(plain)
        check(temp.createNewFile())
        FileOutputStream(temp).use { it.write(bytes); it.fd.sync() }
        check(temp.renameTo(file))
        val verified = read(key)
        try { check(MessageDigest.isEqual(plain, verified)) }
        finally { verified.fill(0) }
    }

    // Explicit first provisioning only. Never generate replacement keys after loss.
    fun provision(): ByteArray = exclusive {
        check(!file.exists() && !temp.exists())
        val key = wrappingKey(true)
        val plain = ByteArray(HEADER)
        val seed = ByteArray(HybridIdentity.PRIVATE_SEED_SIZE)
        try {
            SecureRandom().nextBytes(seed)
            seed.copyInto(plain)
            val encoded = crypto.encodePublicKey(crypto.fromDeviceSeed(seed).publicKey)
            write(key, plain)
            encoded
        } finally { seed.fill(0); plain.fill(0) }
    }

    private fun <T> access(update: Boolean = false, action: (
        HybridIdentity.KeyPair, MutableMap<UUID, Entry>
    ) -> T): T = exclusive {
        check(file.isFile && !temp.exists())
        val key = wrappingKey(false)
        val plain = read(key)
        val seed = ByteArray(HybridIdentity.PRIVATE_SEED_SIZE)
        try {
            val buffer = ByteBuffer.wrap(plain)
            buffer.get(seed)
            val count = buffer.int
            require(count in 0..MAX_PEERS && buffer.remaining() == count * ENTRY)
            val entries = linkedMapOf<UUID, Entry>()
            repeat(count) {
                val id = UUID(buffer.long, buffer.long)
                val revision = buffer.long
                val state = buffer.get().toInt()
                require(revision > 0 && state in 0..3)
                val encoded = ByteArray(HybridIdentity.PUBLIC_KEY_SIZE)
                buffer.get(encoded)
                check(entries.put(id, Entry(encoded, revision, LocalState.values().single { it.wire == state })) == null)
            }
            val value = action(crypto.fromDeviceSeed(seed), entries)
            if (update) {
                check(entries.size <= MAX_PEERS)
                val out = ByteBuffer.allocate(HEADER + entries.size * ENTRY)
                try {
                    out.put(seed).putInt(entries.size)
                    for ((id, e) in entries) {
                        out.putLong(id.mostSignificantBits).putLong(id.leastSignificantBits)
                        out.putLong(e.revision).put(e.state.wire.toByte()).put(e.encoded)
                    }
                    write(key, out.array())
                } finally { out.array().fill(0) }
            }
            value
        } finally { seed.fill(0); plain.fill(0) }
    }

    fun openOrProvision(): ByteArray {
        val exists = exclusive { file.exists() || temp.exists() }
        return if (exists) publicKey() else provision()
    }

    fun knownPeer(encoded: ByteArray): Pin? = access { local, entries ->
        val match = entries.entries.singleOrNull { it.value.encoded.contentEquals(encoded) }
        match?.let {
            check(it.value.trusted) { "Revoked identity" }
            pin(it.key, local, it.value)
        }
    }

    fun trustedPeers(): List<Pin> = access { local, entries ->
        entries.filterValues { it.trusted }.map { (id, entry) -> pin(id, local, entry) }
    }

    fun contacts(): List<Contact> = access { local, entries ->
        entries.filterValues { it.state != LocalState.REVOKED }.map { (id, entry) ->
            Contact(pin(id, local, entry), entry.state)
        }
    }

    fun setLocalState(expected: Contact, next: LocalState) = access(true) { local, entries ->
        val id = expected.pin.contact
        val old = checkNotNull(entries[id])
        check(pin(id,local,old) == expected.pin && old.state == expected.state)
        check(when (old.state) {
            LocalState.ACTIVE -> next == LocalState.BLOCKED || next == LocalState.DELETING
            LocalState.BLOCKED -> next == LocalState.ACTIVE || next == LocalState.DELETING
            else -> false
        })
        entries[id] = Entry(old.encoded,old.revision,next)
    }

    fun finishDeletion(expected: Pin) = access(true) { local, entries ->
        val old = checkNotNull(entries[expected.contact])
        check(old.state == LocalState.DELETING && pin(expected.contact,local,old) == expected)
        entries.remove(expected.contact)
        Unit
    }

    fun publicKey(): ByteArray = access { local, _ -> crypto.encodePublicKey(local.publicKey) }

    private fun pin(id: UUID, local: HybridIdentity.KeyPair, entry: Entry) =
        Pin(id, fingerprint(crypto.encodePublicKey(local.publicKey)), fingerprint(entry.encoded), entry.revision)

    // The user must verify the full fingerprint independently of the relay.
    fun enroll(id: UUID, encoded: ByteArray, verifiedFingerprint: String): Pin {
        require(encoded.size == HybridIdentity.PUBLIC_KEY_SIZE)
        val copy = encoded.copyOf()
        require(fingerprint(copy) == verifiedFingerprint)
        crypto.decodePublicKey(copy)
        return access(true) { local, entries ->
            require(!copy.contentEquals(crypto.encodePublicKey(local.publicKey)))
            check(id !in entries && entries.values.none { it.encoded.contentEquals(copy) })
            val entry = Entry(copy, 1, LocalState.ACTIVE)
            entries[id] = entry
            pin(id, local, entry)
        }
    }

    fun snapshot(id: UUID): Pin = access { local, entries ->
        val entry = checkNotNull(entries[id])
        check(entry.trusted)
        pin(id, local, entry)
    }

    fun revokedSnapshot(id: UUID): Pin = access { local, entries ->
        val entry = checkNotNull(entries[id])
        check(entry.state == LocalState.REVOKED)
        pin(id, local, entry)
    }

    fun revoke(expected: Pin): Pin = change(expected, false)

    fun retrust(expected: Pin, verifiedFingerprint: String): Pin {
        require(expected.peer == verifiedFingerprint)
        return change(expected, true)
    }

    private fun change(expected: Pin, trust: Boolean): Pin = access(true) { local, entries ->
        val id = expected.contact
        val old = checkNotNull(entries[id])
        check(pin(id, local, old) == expected)
        check(old.state == (if (trust) LocalState.REVOKED else LocalState.ACTIVE))
        check(!trust || old.revision < Long.MAX_VALUE - 1)
        val next = Entry(old.encoded, if (old.revision == Long.MAX_VALUE) old.revision else old.revision + 1,
            if (trust) LocalState.ACTIVE else LocalState.REVOKED)
        entries[id] = next
        pin(id, local, next)
    }

    fun requireCurrent(expected: Pin) {
        check(snapshot(expected.contact) == expected)
    }

    // Decision only. Do not suspend, reenter the vault, or publish to a socket here.
    internal fun withCurrent(expected: Pin, decide: () -> Unit) {
        access { local, entries ->
            val entry = checkNotNull(entries[expected.contact])
            check(entry.trusted && pin(expected.contact, local, entry) == expected)
            decide()
        }
    }

    private fun participants(expected: Pin) = access { local, entries ->
        val entry = checkNotNull(entries[expected.contact])
        check(entry.trusted && pin(expected.contact, local, entry) == expected)
        local to crypto.decodePublicKey(entry.encoded)
    }

    // Recheck before and after worker calls. The coordinator still owns the
    // final revision check at durable installation and publication time.
    private fun <T : AutoCloseable> checked(expected: Pin, action: () -> T): T {
        requireCurrent(expected)
        val result = action()
        try { requireCurrent(expected); return result }
        catch (failure: Throwable) { result.close(); throw failure }
    }

    inner class Step<T : AutoCloseable> internal constructor(
        private val expected: Pin, private val output: ByteArray,
        private val owner: AutoCloseable, private val next: (ByteArray) -> T
    ) : AutoCloseable {
        private val pending = java.util.concurrent.atomic.AtomicBoolean(true)
        val frame: ByteArray get() {
            check(pending.get())
            requireCurrent(expected)
            return output.copyOf()
        }
        fun accept(input: ByteArray): T {
            check(pending.compareAndSet(true, false))
            try { return checked(expected) { next(input) } }
            finally { owner.close() }
        }
        override fun close() {
            if (pending.getAndSet(false)) owner.close()
        }
    }

    fun start(expected: Pin): Step<Step<com.example.pqcmessenger.wire.Confirmation>> {
        val (local, peer) = participants(expected)
        return checked(expected) {
            val offer = XWingExchange.start(local, peer)
            Step(expected, offer.m1, offer) { m2 ->
                val ack = offer.accept(m2)
                Step(expected, ack.m3, ack, ack::accept)
            }
        }
    }

    fun respond(expected: Pin, m1: ByteArray, reserve: (ByteArray) -> Boolean): Step<XWingExchange.Staged> {
        val (local, peer) = participants(expected)
        return checked(expected) {
            val reply = XWingExchange.respond(local, peer, m1) {
                requireCurrent(expected)
                reserve(it)
            }
            Step(expected, reply.m2, reply, reply::accept)
        }
    }
}
