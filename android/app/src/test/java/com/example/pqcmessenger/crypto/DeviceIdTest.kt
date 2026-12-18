package com.example.pqcmessenger.crypto

import org.junit.Test

class DeviceIdTest {
    private val server = "PQCN1|pair.example.org|" + "a5".repeat(32)
    private val a = "a".repeat(64)
    private val b = "b".repeat(64)

    @Test fun oneQrRoundTrip() {
        val text = DeviceId.invite(server, a)
        check(PeerQr.render(text).size == 720 * 720)
        check(DeviceId.parse(text) == (server to a))
        check(runCatching { DeviceId.parse("$text|extra") }.isFailure)
        check(runCatching { DeviceId.parse(text.replace("pair.example.org", "127.0.0.1")) }.isFailure)
    }

    @Test fun routeAndCompare() {
        check(DeviceId.normalize(DeviceId.short(a)) == a.take(12))
        check(DeviceId.checkCode(a,b) == DeviceId.checkCode(b,a))
        check(DeviceId.checkCode(a,b) != DeviceId.checkCode(a,b.dropLast(1)+"c"))
        check(runCatching { DeviceId.normalize("12") }.isFailure)
        check(runCatching { DeviceId.checkCode(a,a) }.isFailure)
    }

    @Test fun lookupBindsToExpectedIdentity() {
        val identity = HybridIdentity()
        val raw = identity.encodePublicKey(identity.generateKeyPair().publicKey)
        val hash = IdentityVault.fingerprint(raw)
        val packet = ByteArray(32) { 3 } + raw
        for (target in listOf(null, hash.take(12), hash)) {
            val match = DeviceId.decode(server,a,target,packet)
            check(match.peer.fingerprint == hash)
            check(match.ticket == "PQCN1|pair.example.org|" + "03".repeat(32))
        }
        check(runCatching { DeviceId.decode(server,hash,null,packet) }.isFailure)
        check(runCatching { DeviceId.decode(server,a,b.take(12),packet) }.isFailure)
        check(runCatching { DeviceId.decode(server,a,hash.take(12)+b.drop(12),packet) }.isFailure)
    }
}
