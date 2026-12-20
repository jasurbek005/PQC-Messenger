package com.example.pqcmessenger.crypto

import com.example.pqcmessenger.lan.InternetRelay
import java.io.IOException
import kotlinx.coroutines.*
import kotlinx.coroutines.channels.Channel
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okio.ByteString
import kotlin.random.Random

internal class MailSync(private val store: MailStore) {
    private val wake = Channel<Unit>(Channel.CONFLATED)
    fun notifySend() { wake.trySend(Unit) }

    private class Wire : WebSocketListener() {
        private val replies = Channel<ByteArray>(1)
        override fun onMessage(ws: WebSocket, bytes: ByteString) {
            if (bytes.size() !in 1..4141 || !replies.trySend(bytes.toByteArray()).isSuccess) lost()
        }
        private fun lost() { replies.close(IOException("Connection lost")) }
        override fun onMessage(ws: WebSocket, text: String) = lost()
        override fun onClosing(ws: WebSocket, code: Int, reason: String) = lost()
        override fun onFailure(ws: WebSocket, t: Throwable, response: Response?) = lost()
        suspend fun ask(ws: WebSocket, data: ByteArray): ByteArray {
            if (!ws.send(ByteString.of(*data))) throw IOException()
            return withTimeoutOrNull(20_000L) { replies.receive() } ?: throw IOException()
        }
    }

    suspend fun registerBeforeSharing(service: String) {
        val wire = Wire()
        val socket = InternetRelay.mail(service, wire)
        try {
            check(wire.ask(socket, store.register()).contentEquals(byteArrayOf(0)))
        } finally { socket.cancel() }
    }

    suspend fun run(
        status: suspend (String) -> Unit, refresh: suspend () -> Unit,
        background: Boolean = false, received: () -> Unit = {}
    ) {
        val service = checkNotNull(store.service())
        var backoff = 1000L
        var nextRecovery = 0L
        val ok = byteArrayOf(0)
        while (true) {
            currentCoroutineContext().ensureActive()
            status("Ulanmoqda…")
            val wire = Wire()
            val socket = InternetRelay.mail(service, wire)
            var recovery: Job? = null
            try {
                if (!wire.ask(socket, store.register()).contentEquals(ok)) throw IOException()
                // Do not launch media work from the background text job.
                val elapsed = android.os.SystemClock.elapsedRealtime()
                if (!background) {
                    val wait = (nextRecovery - elapsed).coerceAtLeast(0L)
                    recovery = CoroutineScope(currentCoroutineContext()).launch(Dispatchers.IO) {
                        delay(wait)
                        nextRecovery = android.os.SystemClock.elapsedRealtime() + 60_000L
                        try { store.recoverMedia() }
                        catch (e: CancellationException) { throw e }
                        catch (_: Exception) { /* Media failure must not interrupt text sync. */ }
                    }
                }
                var cycles = 0
                while (true) {
                    currentCoroutineContext().ensureActive()
                    var notice = "Ulangan"
                    var changed = false
                    val out = store.next()
                    if (out != null) {
                        val result = wire.ask(socket, out.frame)
                        when {
                            result.contentEquals(ok) -> {
                                store.sent(out.id)
                                changed = true
                            }
                            result.contentEquals(byteArrayOf(1)) -> notice = "Navbat to‘la • Keyinroq yuboriladi"
                            result.contentEquals(byteArrayOf(2)) -> notice = "Kontakt hali ulanmagan • Navbatda"
                            else -> throw IOException()
                        }
                    }
                    val viewed = store.pendingRead()
                    if (viewed != null) {
                        if (!wire.ask(socket,viewed.frame).contentEquals(ok)) throw IOException()
                        store.readSent(viewed.id)
                        changed = true
                    }
                    val proof = wire.ask(socket, store.pollProof())
                    if (!proof.contentEquals(ok)) {
                        val consume = store.applyProof(proof)
                        refresh()
                        if (!wire.ask(socket,consume).contentEquals(ok)) throw IOException()
                        changed = true
                    }
                    val item = wire.ask(socket, byteArrayOf(3))
                    if (!item.contentEquals(ok)) {
                        val receipt = store.receive(item)
                        if (receipt.fresh) received()
                        refresh()
                        if (!wire.ask(socket, receipt.ack).contentEquals(ok)) throw IOException()
                        changed = true
                    } else if (changed) refresh()
                    status(notice)
                    if (background && (!changed || cycles >= 31)) return
                    if (++cycles >= 5) backoff = 1000L
                    if (changed) delay(1000L) else withTimeoutOrNull(3000L) { wake.receive() }
                }
            } catch (e: IOException) {
                if (background) return
                status("Aloqa uzildi • Avtomatik qayta ulanadi")
            } finally {
                socket.cancel()
                recovery?.cancelAndJoin()
            }
            delay(backoff + Random.nextLong(500))
            backoff = minOf(60_000L, backoff * 2)
        }
    }
}
