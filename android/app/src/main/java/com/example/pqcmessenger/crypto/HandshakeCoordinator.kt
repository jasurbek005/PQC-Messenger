package com.example.pqcmessenger.crypto

import com.example.pqcmessenger.wire.Confirmation
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import java.security.MessageDigest

/** One coordinator per attempt. Run on a serialized worker, never the UI thread. */
internal class HandshakeCoordinator(
    private val vault: IdentityVault,
    private val pin: IdentityVault.Pin,
    private val store: PqcmSession.Store,
    private val claimOnce: (String) -> Boolean,
    private val nowMs: () -> Long
) : AutoCloseable {
    enum class State { NEW, WAIT_M2, WAIT_M3, WAIT_M4, ESTABLISHED, CLOSED }
    private val gate = Any()
    private var busy = false
    @Volatile var state = State.NEW
        private set
    private var started = -1L
    private var previous = -1L
    private var offer: IdentityVault.Step<IdentityVault.Step<Confirmation>>? = null
    private var response: IdentityVault.Step<XWingExchange.Staged>? = null
    private var ack: IdentityVault.Step<Confirmation>? = null
    private var session: PqcmSession? = null

    private fun deadline() {
        if (state == State.ESTABLISHED) return
        val now = nowMs()
        check(now >= 0 && now >= previous)
        if (started < 0) started = now
        check(now - started < 60_000L) { "Handshake expired" }
        previous = now
    }

    private suspend fun guard() {
        currentCoroutineContext().ensureActive()
        check(state != State.CLOSED)
        vault.requireCurrent(pin)
        deadline()
        check(state != State.CLOSED)
    }

    private fun claim(role: PqcmV1.Role, first: ByteArray): Boolean {
        check(first.size == 8601)
        deadline()
        check(state != State.CLOSED)
        // Same byte order as ContextIdentity.replay_key in integrated_v1.py.
        val digest = MessageDigest.getInstance("SHA-256")
        digest.update("PQC-Messenger-HS-v1-Replay".toByteArray())
        digest.update(role.wire.toByte())
        val initiator = role == PqcmV1.Role.INITIATOR
        digest.update(first, if (initiator) 44 else 2028, 1984)
        digest.update(first, if (initiator) 2028 else 44, 1984)
        digest.update(first, 12, 32)
        val key = digest.digest().joinToString("") { "%02x".format(it.toInt() and 255) }
        return claimOnce("pqch1:" + key)
    }

    suspend fun start(): ByteArray = transition(State.NEW, State.WAIT_M2) {
        val step = vault.start(pin)
        offer = step
        val frame = step.frame
        check(claim(PqcmV1.Role.INITIATOR, frame))
        frame
    }

    suspend fun receiveM1(frame: ByteArray): ByteArray = transition(State.NEW, State.WAIT_M3) {
        val step = vault.respond(pin, frame) { claim(PqcmV1.Role.RESPONDER, it) }
        response = step
        step.frame
    }

    suspend fun receiveM2(frame: ByteArray): ByteArray = transition(State.WAIT_M2, State.WAIT_M4) {
        val step = checkNotNull(offer).accept(frame)
        offer = null
        ack = step
        step.frame
    }

    private suspend fun install(role: PqcmV1.Role, keys: Confirmation) {
        guard()
        session = PqcmSession.install(store, role, keys.sid, keys)
    }

    suspend fun receiveM3(frame: ByteArray): ByteArray = transition(State.WAIT_M3, State.ESTABLISHED) {
        val staged = checkNotNull(response).accept(frame)
        response = null
        try {
            install(PqcmV1.Role.RESPONDER, staged.keys)
            staged.m4
        } finally { staged.close() }
    }

    suspend fun receiveM4(frame: ByteArray) {
        transition(State.WAIT_M4, State.ESTABLISHED) {
            val keys = checkNotNull(ack).accept(frame)
            ack = null
            try { install(PqcmV1.Role.INITIATOR, keys) } finally { keys.close() }
            ByteArray(0)
        }
    }

    suspend fun send(body: ByteArray): ByteArray = transition(State.ESTABLISHED, State.ESTABLISHED) {
        checkNotNull(session).send(body)
    }

    suspend fun receive(packet: ByteArray): ByteArray = transition(State.ESTABLISHED, State.ESTABLISHED) {
        checkNotNull(session).receive(packet)
    }

    // No lock is held across worker calls, storage or coroutine suspension.
    private suspend fun transition(
        from: State, to: State, action: suspend () -> ByteArray
    ): ByteArray {
        synchronized(gate) {
            check(!busy && state == from) { "Wrong handshake state or overlapping operation" }
            busy = true
        }
        var result: ByteArray? = null
        var published = false
        try {
            guard()
            val output = action()
            result = output
            val context = currentCoroutineContext()
            // Serialize the final state decision with pin updates. No I/O inside gate.
            vault.withCurrent(pin) {
                deadline()
                context.ensureActive()
                synchronized(gate) {
                    check(state == from)
                    state = to
                }
            }
            // Keep exclusive ownership until vault cleanup has also succeeded.
            synchronized(gate) {
                context.ensureActive()
                check(state == to)
                published = true
                busy = false
            }
            return output
        } finally {
            if (!published) {
                result?.fill(0)
                synchronized(gate) {
                    state = State.CLOSED
                    busy = false
                    release()
                }
            }
        }
    }

    private fun release() {
        offer?.close(); offer = null
        response?.close(); response = null
        ack?.close(); ack = null
        session?.close(); session = null
    }

    override fun close() = synchronized(gate) {
        state = State.CLOSED
        if (!busy) release()
    }
}
