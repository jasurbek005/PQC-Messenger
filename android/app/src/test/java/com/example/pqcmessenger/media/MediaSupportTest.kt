package com.example.pqcmessenger.media

import org.junit.Assert.*
import org.junit.Test
import java.security.GeneralSecurityException

class MediaSupportTest {
    private fun b(n: Int) = ByteArray(32) { n.toByte() }
    private fun route(q: ByteArray = b(4)) = MediaSupport(b(1),b(2),b(11),b(12),q,600)
    private fun hex(s: String) = s.chunked(2).map { it.toInt(16).toByte() }.toByteArray()
    private val tag = hex("584d48751374742b47ed53db17d41efa5e5311c991b1d975b56d0284b8032242")
    private val answer = hex("5dabd12c221b0433e4e5dfbfef7c9c4bf99faae330df8f72ade65b05d882c728")
    private fun reject(block: () -> Unit) {
        try { block(); fail("Expected rejection") }
        catch (_: IllegalArgumentException) {}
        catch (_: GeneralSecurityException) {}
    }
    @Test fun challengeVector() { assertArrayEquals(tag,route().challenge(b(6),0)) }
    @Test fun replyVector() { assertArrayEquals(answer,route().reply(b(6),b(7),tag,599)) }
    @Test fun fixedExpiry() {
        for (now in listOf(0L,599L)) assertEquals(604800L,route().verify(b(6),b(7),tag,answer,now))
    }
    @Test fun staleAndFuture() {
        reject { route().verify(b(6),b(7),tag,answer,600) }
        reject { MediaSupport(b(1),b(2),b(11),b(12),b(4),601).challenge(b(6),0) }
    }
    @Test fun wrongRoute() {
        reject { route(b(5)).reply(b(6),b(7),tag,0) }
        reject { MediaSupport(b(1),b(2),b(12),b(11),b(4),600).reply(b(6),b(7),tag,0) }
        reject { route().verify(b(6),b(8),tag,answer,0) }
    }
    @Test fun forgedTags() {
        reject { route().verify(b(6),b(7),tag,answer.copyOf(31),0) }
        reject { route().verify(b(6),b(7),tag,answer.copyOf().also { it[31]++ },0) }
        reject { route().reply(b(6),b(7),b(0),0) }
    }
    @Test fun idSnapshot() {
        reject { route(b(0)) }
        val q = b(4)
        val r = route(q)
        q.fill(0)
        assertArrayEquals(tag,r.challenge(b(6),0))
    }
    private fun offer(): MediaWire.Offer {
        val id = MediaContext.newTransferId()
        val data = MediaSender(MediaContext(b(1),b(2),id),b(6)).use {
            it.sealChunk(byteArrayOf(1))
            it.finish("image/png","test.png").sealedManifest
        }
        return MediaWire.Offer(id,500,1,data)
    }
    @Test fun inspectName() {
        val m = MediaSupport.inspect(offer(),b(1),b(2),b(6),499)
        assertEquals("test.png",m.filename)
        assertEquals(1,m.size)
    }
    @Test fun rejectInvalidOffer() {
        val o = offer()
        reject { MediaSupport.inspect(o,b(1),b(2),b(6),500) }
        reject { MediaSupport.inspect(MediaWire.Offer(o.id,500,2,o.manifest),b(1),b(2),b(6),1) }
        o.manifest[0]++
        reject { MediaSupport.inspect(o,b(1),b(2),b(6),1) }
    }
}
