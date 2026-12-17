package com.example.pqcmessenger.crypto

import java.io.File
import com.google.zxing.*
import com.google.zxing.common.HybridBinarizer
import com.google.zxing.qrcode.QRCodeReader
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

private fun roundTrip(frame: String): String {
    val image = RGBLuminanceSource(PeerQr.SIDE, PeerQr.SIDE, PeerQr.render(frame))
    return QRCodeReader().decode(BinaryBitmap(HybridBinarizer(image)),
        mapOf(DecodeHintType.TRY_HARDER to true)).text
}

private fun scan(local: ByteArray, remote: ByteArray): PeerQr.Candidate {
    val id = IdentityVault.fingerprint(local)
    val mine = PeerQr.frames(local)
    val parts = PeerQr.frames(remote).map(::roundTrip)
    val reader = PeerQr.Collector(id)
    check(runCatching { reader.accept(mine.first()) }.isFailure)
    check(runCatching { reader.accept("PQCH1|relay") }.isFailure)
    listOf(3, 1, 1, 0).forEach { reader.accept(parts[it]) }
    check(reader.progress == 3 && runCatching { reader.finish() }.isFailure)
    val mixed = parts[2].replaceRange(6, 70, "A".repeat(64))
    check(runCatching { reader.accept(mixed) }.isFailure)
    val bad = PeerQr.Collector(id)
    parts.dropLast(1).forEach(bad::accept)
    val last = parts.last()
    bad.accept(last.dropLast(1) + if (last.last() == '0') "1" else "0")
    check(runCatching { bad.finish() }.isFailure)
    reader.accept(parts[2])
    return reader.finish()
}

private suspend fun exercise(code: String, dir: File) = coroutineScope {
    val a = vault(File(dir, "alice"))
    val b = vault(File(dir, "bob"))
    val alice = a.openOrProvision()
    val bob = b.openOrProvision()
    check(a.openOrProvision().contentEquals(alice))
    val first = scan(alice, bob)
    val second = scan(bob, alice)
    check(runCatching { first.confirm(a, second.fingerprint) }.isFailure)
    check(a.trustedPeers().isEmpty() && b.trustedPeers().isEmpty())
    val ap = first.confirm(a, IdentityVault.fingerprint(bob))
    val bp = second.confirm(b, IdentityVault.fingerprint(alice))
    check(first.confirm(a, ap.peer) == ap && a.trustedPeers() == listOf(ap))
    val historyKey = KeyGenerator.getInstance("AES").apply { init(256) }.generateKey()
    val folder = File(dir, "history")
    fun reopen() = LanHistory(folder, a, ap) { historyKey }
    val history = reopen()
    check(history.load().isEmpty())
    val sa = Store()
    val sb = Store()
    val clock = { System.nanoTime() / 1000000L }
    fun left() = LanLink(HandshakeCoordinator(a, ap, sa, mutableSetOf<String>()::add, clock),
        LanChat.role(ap))
    val pin = code.split('|')[3]
    val fake = (if (pin.first() == '0') "1" else "0") + pin.drop(1)
    val result = runCatching { left().run(code.replace(pin, fake), { error("bad pin") }, {}) }
    check(result.exceptionOrNull() is java.io.IOException && sa.installed == null)
    val x = left()
    val y = LanLink(HandshakeCoordinator(b, bp, sb, mutableSetOf<String>()::add, clock),
        LanChat.role(bp))
    check(LanChat.role(ap) != LanChat.role(bp))
    check(runCatching { LanChat.role(ap.copy(peer = ap.local)) }.isFailure)
    check(!LanChat.send(x, "early"))
    val malformed = byteArrayOf(0xc0.toByte(), 0x80.toByte())
    check(runCatching { LanChat.receive(malformed) }.isFailure)
    check(malformed.all { it == 0.toByte() })
    val ready = Channel<Unit>(2)
    val atA = Channel<ByteArray>(2)
    val atB = Channel<ByteArray>(2)
    check(!x.trySend(byteArrayOf(1)))
    val jobs = listOf(x to atA, y to atB).map { (link, inbox) ->
        launch { link.run(code, { check(ready.trySend(Unit).isSuccess) },
            { bytes ->
                if (link === x) history.append(false, LanChat.receive(bytes.copyOf()))
                check(inbox.trySend(bytes).isSuccess)
            }, onQueued = { bytes ->
                if (link === x && bytes.size <= LanChat.MAX_TEXT_BYTES)
                    history.append(true, LanChat.receive(bytes))
            }) }
    }
    try {
        repeat(2) { ready.receive() }
        check(!x.trySend(ByteArray(0)) && !x.trySend(ByteArray(65537)))
        check(!LanChat.send(x, "  "))
        check(!LanChat.send(x, "🔐".repeat(1025)))
        check(LanChat.send(x, "Salom 🔐"))
        check(LanChat.send(y, "Javob"))
        check(LanChat.receive(atB.receive()) == "Salom 🔐")
        check(LanChat.receive(atA.receive()) == "Javob")
        val limit = "🔐".repeat(1024)
        check(LanChat.send(y, limit))
        check(LanChat.receive(atA.receive()) == limit)
        println("PASS automatic roles, strict UTF-8, byte limits and two-way text")
        val large = ByteArray(65536) { it.toByte() }
        check(x.trySend(large))
        check(atB.receive().contentEquals(large))
        check(sa.sent == 2L && sb.received == 1L && sb.sent == 2L && sa.received == 1L)
    } finally {
        jobs.forEach { it.cancel() }
        jobs.joinAll()
    }
    check(!LanChat.send(x, "closed"))
    val rows = reopen().load()
    check(rows.filter { it.outgoing }.map { it.text } == listOf("Salom 🔐"))
    check(rows.filterNot { it.outgoing }.map { it.text } == listOf("Javob", "🔐".repeat(1024)))
    val file = folder.listFiles()!!.single { it.extension == "gcm" }
    val sealed = file.readBytes()
    check("Salom" !in sealed.decodeToString())
    val wrong = KeyGenerator.getInstance("AES").apply { init(256) }.generateKey()
    check(runCatching { LanHistory(folder, a, ap) { wrong }.load() }.isFailure)
    val third = vault(File(dir, "third")).provision()
    val other = a.enroll(java.util.UUID.randomUUID(), third, IdentityVault.fingerprint(third))
    val secondHistory = LanHistory(folder, a, other) { historyKey }
    secondHistory.append(false, "Separate")
    val foreign = folder.listFiles()!!.single { it.extension == "gcm" && it != file }
    file.writeBytes(foreign.readBytes())
    check(runCatching { history.load() }.isFailure)
    for (pos in listOf(0, 12, sealed.lastIndex)) {
        val damaged = sealed.copyOf()
        damaged[pos] = (damaged[pos].toInt() xor 1).toByte()
        file.writeBytes(damaged)
        check(runCatching { history.load() }.isFailure)
        check(runCatching { history.append(true, "Never overwrite") }.isFailure)
        check(file.readBytes().contentEquals(damaged))
    }
    file.writeBytes(sealed)
    File(folder, file.name + ".new").writeBytes(byteArrayOf(0))
    check(reopen().load() == rows)
    repeat(101) { history.append(false, "row-$it") }
    check(reopen().load().map { it.text } == (1..100).map { "row-$it" })
    secondHistory.clear()
    check(secondHistory.load().isEmpty() && history.load().size == 100)
    a.revoke(other)
    println("PASS encrypted reopen, isolation, corruption, rollover and selective clear")
    a.revoke(ap)
    check(runCatching { history.load() }.isFailure)
    check(runCatching { history.append(false, "late") }.isFailure)
    check(runCatching { history.clear() }.isFailure)
    check(runCatching { first.confirm(a, ap.peer) }.isFailure)
    check(a.trustedPeers().isEmpty())
    println("PASS QR roundtrip, ordering, corruption, explicit trust and revocation")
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
