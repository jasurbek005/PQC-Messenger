package com.example.pqcmessenger.crypto

import com.example.pqcmessenger.lan.InternetRelay
import org.junit.Test

class InternetTest {
    @Test fun strictInvitation() {
        val token = "fe".repeat(32)
        val host = "example-123.trycloudflare.com"
        check(InternetRelay.host("PQCN1|$host|$token") == host)
        for (invalid in listOf("localhost", "127.0.0.1", "192.168.0.1", "http://a.org",
                "a.com:80", "a.com/test", "a.org@b.org", "a..org", "a.org?", "a.org#z")) {
            check(runCatching { InternetRelay.host("PQCN1|$invalid|$token") }.isFailure)
        }
        for (invalid in listOf("PQCH1|$host|$token", "PQCN1|$host|123", "PQCN1|$host|$token|")) {
            check(runCatching { InternetRelay.host(invalid) }.isFailure)
        }
    }

    @Test fun remoteContact() {
        val keys = HybridIdentity()
        val raw = keys.encodePublicKey(keys.generateKeyPair().publicKey)
        val id = IdentityVault.fingerprint(raw)
        val card = PeerQr.card(raw)
        val local = "0".repeat(64)
        check(card.length == 4039 && PeerQr.fromText(local, card).fingerprint == id)
        check(runCatching { PeerQr.fromText(id, card) }.isFailure)
        check(runCatching { PeerQr.fromText(local, card.dropLast(1)) }.isFailure)
        val changed = card.dropLast(1) + if (card.last() == 'A') "B" else "A"
        check(runCatching { PeerQr.fromText(local, changed) }.isFailure)
    }
}
