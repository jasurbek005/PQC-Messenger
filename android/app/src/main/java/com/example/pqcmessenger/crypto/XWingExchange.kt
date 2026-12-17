package com.example.pqcmessenger.crypto

import com.example.pqcmessenger.wire.Confirmation
import org.bouncycastle.pqc.crypto.xwing.XWingPrivateKeyParameters
import org.bouncycastle.pqc.crypto.xwing.XWingPublicKeyParameters
import java.nio.ByteBuffer
import java.security.SecureRandom
import java.util.concurrent.atomic.AtomicReference

/**
 * CPU-only PQCH v1 frame construction. The coordinator supplies trusted peer keys,
 * durable admission and publication decisions. A candidate is not a live session.
 */
internal object XWingExchange {
    private val kem = XWingHybridKem()
    private val identity = HybridIdentity()
    private val random = SecureRandom()
    private val init = "PQC-Messenger-HS-v1-INIT".toByteArray()
    private val response = "PQC-Messenger-HS-v1-RESPONSE".toByteArray()

    private fun nonce() = ByteArray(32).also(random::nextBytes)

    private fun prefix(kind: Int, hid: ByteArray): ByteArray =
        ByteBuffer.allocate(44).putInt(0x50514348).put(1).put(kind.toByte())
            .putShort(1).putInt(if (kind == 1) 8589 else 4589).put(hid).array()

    private fun signed(pair: HybridIdentity.KeyPair, bytes: ByteArray, context: ByteArray): ByteArray {
        val signature = identity.sign(pair.privateKey, bytes, context)
        check(identity.verify(pair.publicKey, bytes, signature, context))
        return signature
    }

    private fun snapshot(input: ByteArray, size: Int): ByteArray {
        require(input.size == size)
        return input.copyOf()
    }

    fun start(local: HybridIdentity.KeyPair, peer: HybridIdentity.PublicKey): Offer {
        val from = identity.encodePublicKey(local.publicKey)
        val to = identity.encodePublicKey(peer)
        require(!from.contentEquals(to))
        val pair = kem.generateKeyPair()
        val pk = kem.encodePublicKey(pair.public as XWingPublicKeyParameters)
        val unsigned = prefix(1, nonce()) + from + to + pk
        check(unsigned.size == 5228)
        return Offer(unsigned + signed(local, unsigned, init), peer, pair.private as XWingPrivateKeyParameters)
    }

    class Offer internal constructor(
        private val first: ByteArray,
        private val peer: HybridIdentity.PublicKey,
        privateKey: XWingPrivateKeyParameters
    ) : AutoCloseable {
        private val pending = AtomicReference<XWingPrivateKeyParameters?>(privateKey)
        val m1 get() = first.copyOf()

        // Atomically consume even on malformed M2. A retry requires a fresh M1.
        fun accept(input: ByteArray): AwaitAck {
            val key = checkNotNull(pending.getAndSet(null))
            val second = snapshot(input, 4601)
            require(second.copyOfRange(0,44).contentEquals(prefix(2, first.copyOfRange(12,44))))
            require(identity.verify(peer, first + second.copyOf(1196),
                second.copyOfRange(1196,4569), response))
            val secret = kem.decapsulate(key, second.copyOfRange(76,1196))
            return transfer(secret) {
                AwaitAck(first, second, Confirmation.makeM3(secret, first, second), secret)
            }
        }

        override fun close() { pending.set(null) }
    }

    // reserve must atomically admit this authenticated M1 or reject its replay.
    // The caller owns cleanup of a successful reservation if subsequent work fails.
    fun respond(local: HybridIdentity.KeyPair, peer: HybridIdentity.PublicKey,
                input: ByteArray, reserve: (ByteArray) -> Boolean): AwaitConfirm {
        val first = snapshot(input, 8601)
        val hid = first.copyOfRange(12,44)
        val from = identity.encodePublicKey(peer)
        val to = identity.encodePublicKey(local.publicKey)
        require(!from.contentEquals(to))
        require(first.copyOf(4012).contentEquals(prefix(1,hid) + from + to))
        require(identity.verify(peer, first.copyOf(5228), first.copyOfRange(5228,8601), init))
        val pk = kem.decodePublicKey(first.copyOfRange(4012,5228))
        check(reserve(first.copyOf()))
        val result = kem.encapsulate(pk)
        return transfer(result.sharedSecret) {
            val unsigned = prefix(2,hid) + nonce() + result.ciphertext
            check(unsigned.size == 1196)
            val s2 = unsigned + signed(local, first + unsigned, response)
            val second = Confirmation.makeM2(result.sharedSecret, first, s2)
            AwaitConfirm(first, second, result.sharedSecret)
        }
    }

    private fun <T> transfer(secret: ByteArray, build: () -> T): T {
        var handedOff = false
        try {
            val result = build()
            handedOff = true
            return result
        } finally {
            if (!handedOff) secret.fill(0)
        }
    }

    class AwaitConfirm internal constructor(
        private val first: ByteArray, private val second: ByteArray, secret: ByteArray
    ) : AutoCloseable {
        private val pending = AtomicReference<ByteArray?>(secret)
        val m2 get() = second.copyOf()

        fun accept(input: ByteArray): Staged {
            val key = checkNotNull(pending.getAndSet(null))
            try {
                val third = snapshot(input,76)
                val ack = Confirmation.makeM4(key, first, second, third)
                return Staged(ack, Confirmation(key, first, second, third, ack))
            } finally { key.fill(0) }
        }

        override fun close() { pending.getAndSet(null)?.fill(0) }
    }

    class AwaitAck internal constructor(
        private val first: ByteArray, private val second: ByteArray,
        private val third: ByteArray, secret: ByteArray
    ) : AutoCloseable {
        private val pending = AtomicReference<ByteArray?>(secret)
        val m3 get() = third.copyOf()

        fun accept(input: ByteArray): Confirmation {
            val key = checkNotNull(pending.getAndSet(null))
            try { return Confirmation(key, first, second, third, snapshot(input,76)) }
            finally { key.fill(0) }
        }

        override fun close() { pending.getAndSet(null)?.fill(0) }
    }

    class Staged internal constructor(private val ack: ByteArray, val keys: Confirmation) : AutoCloseable {
        val m4 get() = ack.copyOf()
        override fun close() = keys.close()
    }
}
