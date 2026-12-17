package com.example.pqcmessenger.crypto

import java.io.File
import java.util.UUID
import javax.crypto.KeyGenerator
import kotlin.system.exitProcess
import kotlinx.coroutines.*
import kotlinx.coroutines.channels.Channel

private class Store : PqcmSession.Store {
    var installed: String? = null
    var sent = 0L
    var received = -1L
    override suspend fun installNew(id: String, role: PqcmV1.Role, send: ByteArray, receive: ByteArray) {
        check(installed == null)
        installed = id
    }
    override suspend fun advance(id: String, outgoing: Boolean, expected: Long, next: Long) {
        check(id == installed && expected == if (outgoing) sent else received)
        if (outgoing) sent = next else received = next
    }
}

private fun vault(dir: File): IdentityVault {
    check(dir.mkdir())
    val key = KeyGenerator.getInstance("AES").apply { init(256) }.generateKey()
    return IdentityVault(dir) { key }
}

private suspend fun exercise(code: String, dir: File) = coroutineScope {
    val a = vault(File(dir, "alice"))
    val b = vault(File(dir, "bob"))
    val alice = a.provision()
    val bob = b.provision()
    val ap = a.enroll(UUID.randomUUID(), bob, IdentityVault.fingerprint(bob))
    val bp = b.enroll(UUID.randomUUID(), alice, IdentityVault.fingerprint(alice))
    val sa = Store()
    val sb = Store()
    val clock = { System.nanoTime() / 1000000L }
    fun left() = LanLink(HandshakeCoordinator(a, ap, sa, mutableSetOf<String>()::add, clock),
        PqcmV1.Role.INITIATOR)
    val pin = code.split('|')[3]
    val fake = (if (pin.first() == '0') "1" else "0") + pin.drop(1)
    val result = runCatching { left().run(code.replace(pin, fake), { error("bad pin") }, {}) }
    check(result.exceptionOrNull() is java.io.IOException && sa.installed == null)
    val x = left()
    val y = LanLink(HandshakeCoordinator(b, bp, sb, mutableSetOf<String>()::add, clock),
        PqcmV1.Role.RESPONDER)
    val ready = Channel<Unit>(2)
    val atA = Channel<ByteArray>(2)
    val atB = Channel<ByteArray>(2)
    check(!x.trySend(byteArrayOf(1)))
    val jobs = listOf(x to atA, y to atB).map { (link, inbox) ->
        launch { link.run(code, { check(ready.trySend(Unit).isSuccess) },
            { check(inbox.trySend(it).isSuccess) }) }
    }
    try {
        repeat(2) { ready.receive() }
        check(!x.trySend(ByteArray(0)) && !x.trySend(ByteArray(65537)))
        check(x.trySend("Salom 🔐".encodeToByteArray()))
        check(y.trySend("Javob".encodeToByteArray()))
        check(atB.receive().decodeToString() == "Salom 🔐")
        check(atA.receive().decodeToString() == "Javob")
        val large = ByteArray(65536) { it.toByte() }
        check(x.trySend(large))
        check(atB.receive().contentEquals(large))
        check(sa.sent == 2L && sb.received == 1L && sb.sent == 1L && sa.received == 0L)
    } finally {
        jobs.forEach { it.cancel() }
        jobs.joinAll()
    }
    check(!x.trySend(byteArrayOf(2)))
}

fun main() {
    try {
        val dir = kotlin.io.path.createTempDirectory().toFile()
        try {
            val code = requireNotNull(readLine())
            runBlocking { withTimeout(25000) { exercise(code, dir) } }
            println("PASS pin rejection, M1-M4, bidirectional PQCM, 64 KiB and counters")
        } finally {
            dir.deleteRecursively()
        }
    } catch (e: Throwable) {
        e.printStackTrace()
        exitProcess(1)
    }
    exitProcess(0)
}
