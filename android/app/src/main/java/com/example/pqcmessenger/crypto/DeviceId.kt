package com.example.pqcmessenger.crypto

import com.example.pqcmessenger.lan.InternetRelay
import java.io.IOException
import java.security.MessageDigest
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.withTimeout
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okio.ByteString

internal object DeviceId {
    fun short(hash: String) = hash.take(12).uppercase().chunked(4).joinToString("-")
    fun normalize(value: String): String {
        val id = value.replace("-", "").replace(" ", "").lowercase()
        require(id.matches(Regex("[0-9a-f]{12}")))
        return id
    }

    fun invite(server: String, fingerprint: String): String {
        InternetRelay.host(server)
        require(fingerprint.matches(Regex("[0-9a-f]{64}")))
        return "PQCD1|" + server.substringAfter('|') + "|" + fingerprint
    }

    fun parse(text: String): Pair<String, String> {
        require(text.length <= 270 && text.startsWith("PQCD1|"))
        val server = "PQCN1|" + text.substringAfter('|').substringBeforeLast('|')
        val hash = text.substringAfterLast('|')
        require(invite(server, hash) == text)
        return server to hash
    }

    fun checkCode(a: String, b: String): String {
        require(a != b)
        val input = "PQCM/compare/v1/" + minOf(a, b) + "/" + maxOf(a, b)
        return MessageDigest.getInstance("SHA-256").digest(input.encodeToByteArray())
            .take(16).joinToString("") { "%02X".format(it.toInt() and 255) }
            .chunked(4).joinToString(" ")
    }

    class Match(val peer: PeerQr.Candidate, val ticket: String)

    fun decode(server: String, local: String, target: String?, data: ByteArray): Match {
        require(data.size == 32 + HybridIdentity.PUBLIC_KEY_SIZE)
        val key = data.copyOfRange(32, data.size)
        val hash = IdentityVault.fingerprint(key)
        require(hash != local)
        if (target != null) {
            require(target.length == 12 || target.length == 64)
            require(hash.startsWith(target))
        }
        HybridIdentity().decodePublicKey(key)
        val token = data.take(32).joinToString("") { "%02x".format(it.toInt() and 255) }
        return Match(PeerQr.Candidate(local, key), "PQCN1|${InternetRelay.host(server)}|$token")
    }

    // The ID routes requests. Trust requires comparing the full pair code.
    suspend fun meet(server: String, key: ByteArray, target: String?, waiting: suspend () -> Unit): Match {
        val local = IdentityVault.fingerprint(key)
        val id = target?.take(12) ?: ""
        require(id.isEmpty() || (normalize(id) == id && !local.startsWith(id)))
        val events = Channel<ByteArray>(2)
        val socket = InternetRelay.pairing(server, object : WebSocketListener() {
            override fun onOpen(ws: WebSocket, response: Response) {
                if (!ws.send(ByteString.of(*(id.encodeToByteArray() + key)))) events.close()
            }
            override fun onMessage(ws: WebSocket, text: String) {
                if (text != "WAIT" || !events.trySend(byteArrayOf()).isSuccess) events.close(IOException("Unavailable"))
            }
            override fun onMessage(ws: WebSocket, bytes: ByteString) {
                if (bytes.size() != 2016 || !events.trySend(bytes.toByteArray()).isSuccess) events.close()
            }
            override fun onFailure(ws: WebSocket, t: Throwable, response: Response?) { events.close(t) }
            override fun onClosing(ws: WebSocket, code: Int, reason: String) {
                ws.close(1000, null)
                events.close()
            }
        })
        try {
            return withTimeout(200_000L) {
                if (target == null) {
                    check(events.receive().isEmpty())
                    waiting()
                }
                decode(server, local, target, events.receive())
            }
        } finally {
            events.cancel()
            socket.cancel()
        }
    }
}
