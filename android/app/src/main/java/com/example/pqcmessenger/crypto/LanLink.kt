package com.example.pqcmessenger.crypto

import com.example.pqcmessenger.lan.Relay
import com.example.pqcmessenger.lan.InternetRelay
import com.example.pqcmessenger.wire.HostPacket
import java.io.IOException
import java.util.concurrent.atomic.AtomicBoolean
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeout
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okio.ByteString

/** Single-use. One worker serializes all coordinator transitions and callbacks. */
internal class LanLink(
    private val coordinator: HandshakeCoordinator,
    private val role: PqcmV1.Role
) : AutoCloseable {
    private sealed interface Event
    private class Control(val text: String) : Event
    private class Incoming(val data: ByteArray) : Event
    private class Outgoing(val data: ByteArray) : Event

    private val started = AtomicBoolean()
    private val stopped = AtomicBoolean()
    private val events = Channel<Event>(16, onUndeliveredElement = {
        if (it is Outgoing) it.data.fill(0)
    })
    @Volatile private var ready = false
    @Volatile private var socket: WebSocket? = null

    private fun fail() {
        if (stopped.compareAndSet(false, true)) {
            ready = false
            events.close(IOException("LAN connection lost or invalid"))
            socket?.cancel()
            coordinator.close()
        }
    }

    private val listener = object : WebSocketListener() {
        override fun onMessage(ws: WebSocket, text: String) {
            if (text !in setOf("WAIT", "READY") || !events.trySend(Control(text)).isSuccess) fail()
        }

        override fun onMessage(ws: WebSocket, bytes: ByteString) {
            if (bytes.size() !in 67..(HostPacket.MAX + 66) ||
                !events.trySend(Incoming(bytes.toByteArray())).isSuccess) fail()
        }

        override fun onClosing(ws: WebSocket, code: Int, reason: String) = fail()
        override fun onClosed(ws: WebSocket, code: Int, reason: String) = fail()
        override fun onFailure(ws: WebSocket, t: Throwable, response: Response?) = fail()
    }

    /** True means queued locally. No delivery acknowledgement is implied. */
    fun trySend(body: ByteArray): Boolean {
        if (!ready || stopped.get() || body.size !in 1..HostPacket.MAX) return false
        val copy = body.copyOf()
        if (events.trySend(Outgoing(copy)).isSuccess) return true
        copy.fill(0)
        return false
    }

    private fun write(frame: ByteArray) {
        if (stopped.get() || socket?.send(ByteString.of(*frame)) != true)
            throw IOException("LAN send failed")
    }

    private suspend fun readFrame(): ByteArray {
        val event = events.receive()
        check(!stopped.get() && event is Incoming)
        return event.data
    }

    private suspend fun handshake() {
        withTimeout(120_000L) {
            val first = events.receive() as? Control ?: error("Expected relay status")
            val status = if (first.text == "WAIT") events.receive() else first
            check(status is Control && status.text == "READY")
        }
        withTimeout(60_000L) {
            when (role) {
                PqcmV1.Role.INITIATOR -> {
                    write(coordinator.start())
                    write(coordinator.receiveM2(readFrame()))
                    coordinator.receiveM4(readFrame())
                }
                PqcmV1.Role.RESPONDER -> {
                    write(coordinator.receiveM1(readFrame()))
                    write(coordinator.receiveM3(readFrame()))
                }
            }
        }
    }

    // Dedicated PQCM session. No user text until the mailbox is installed.
    suspend fun pairMailbox(
        code: String, service: String,
        prepare: suspend () -> ByteArray, accept: (ByteArray) -> Unit
    ) {
        check(started.compareAndSet(false, true))
        try {
            check(InternetRelay.host(code) == InternetRelay.host(service))
            socket = Relay.connectPqch(code, listener)
            handshake()
            withTimeout(50_000L) {
                val offer = prepare()
                try {
                    write(coordinator.send(offer))
                } finally { offer.fill(0) }
                val remote = coordinator.receive(readFrame())
                try { accept(remote) } finally { remote.fill(0) }
                val ack = byteArrayOf(0, 13, 1)
                write(coordinator.send(ack))
                check(coordinator.receive(readFrame()).contentEquals(ack))
            }
        } finally { close() }
    }

    suspend fun run(
        code: String,
        onReady: suspend () -> Unit,
        onMessage: suspend (ByteArray) -> Unit,
        onQueued: suspend (ByteArray) -> Unit = {}
    ) {
        check(started.compareAndSet(false, true))
        try {
            withContext(Dispatchers.IO) {
                check(!stopped.get() && coordinator.state == HandshakeCoordinator.State.NEW)
                socket = Relay.connectPqch(code, listener)
                check(!stopped.get())
                handshake()
                check(!stopped.get() && coordinator.state == HandshakeCoordinator.State.ESTABLISHED)
                ready = true
                onReady()
                for (event in events) {
                    if (stopped.get()) break
                    when (event) {
                        is Control -> error("Unexpected relay status")
                        is Incoming -> {
                            val body = coordinator.receive(event.data)
                            if (!stopped.get()) onMessage(body)
                        }
                        is Outgoing -> try {
                            write(coordinator.send(event.data))
                            // Local WebSocket admission only. No remote acknowledgement.
                            onQueued(event.data)
                        } finally {
                            event.data.fill(0)
                        }
                    }
                }
            }
        } finally {
            close()
        }
    }

    override fun close() {
        stopped.set(true)
        ready = false
        events.cancel()
        socket?.cancel()
        coordinator.close()
    }
}
