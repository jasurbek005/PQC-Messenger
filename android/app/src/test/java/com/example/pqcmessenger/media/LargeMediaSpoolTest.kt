package com.example.pqcmessenger.media

import org.junit.Test
import org.junit.Assert.*
import org.junit.Rule
import org.junit.rules.TemporaryFolder
import java.util.concurrent.CancellationException

class LargeMediaSpoolTest {
    @get:Rule val tmp=TemporaryFolder()
    private val a=ByteArray(32){1}
    private val b=ByteArray(32){2}
    private val root=ByteArray(32){3}
    private val kind=LargeMediaKind.VIDEO
    private val data=ByteArray(131073){it.toByte()}
    private val size=data.size.toLong()
    private val plan=LargeMediaPlan(kind,size)
    private fun spool()=LargeMediaSpool(tmp.root,"a".repeat(64))
    private fun stage()=spool().stage(a,b,root,kind,size,data.inputStream()){}
    private fun files()=tmp.root.resolve("pqcm-v2-out").listFiles()!!.toList()
    @Test fun reopenAndVerify() {
        val id=stage()
        assertArrayEquals(MediaCrypto.hash(data),spool().verify(a,b,root,kind,size,id){})
    }
    @Test fun retryIsStableAndShort() {
        val id=stage()
        val first=spool().retry(id,plan,1).encode(a,b)
        assertEquals(121,first.size)
        assertArrayEquals(first,spool().retry(id,plan,1).encode(a,b))
    }
    @Test fun budgetBoundaries() {
        val p=LargeMediaPlan(kind,104857600)
        val n=LargeMediaSpool.bytes(p)
        assertEquals(104870400L,n)
        val used=LargeMediaSpool.BUDGET-n
        val free=LargeMediaSpool.FLOOR+n
        assertTrue(LargeMediaSpool.fits(used,free,p))
        assertFalse(LargeMediaSpool.fits(used+1,free,p))
        assertFalse(LargeMediaSpool.fits(used,free-1,p))
    }
    @Test fun cancellationKeepsOnlyReservation() {
        var calls=0
        try {
            spool().stage(a,b,root,kind,size,data.inputStream()) {
                if(++calls==7) throw CancellationException()
            }
            fail()
        } catch (_:CancellationException) {}
        assertEquals(32L,files().single().length())
    }
    @Test fun incompleteInputNotPublished() {
        try { spool().stage(a,b,root,kind,size+1,data.inputStream()){}; fail() }
        catch (_:IllegalArgumentException) {}
        assertEquals("reserved.ids",files().single().name)
    }
    @Test fun releasePreservesReservationAndOtherFile() {
        val id=stage()
        val keep=stage()
        spool().release(id)
        assertEquals(64L,files().single{it.name=="reserved.ids"}.length())
        assertArrayEquals(MediaCrypto.hash(data),spool().verify(a,b,root,kind,size,keep){})
    }
    @Test(expected=java.io.FileNotFoundException::class)
    fun differentScopeCannotRead() {
        val id=stage()
        LargeMediaSpool(tmp.root,"b".repeat(64)).retry(id,plan,0)
    }
    @Test(expected=IllegalArgumentException::class)
    fun rejectBadOffset() { spool().retry(stage(),plan,2) }
    @Test fun abandonedPartCleanup() {
        spool()
        val f=tmp.root.resolve("pqcm-v2-out/"+"a".repeat(64)+"-"+"b".repeat(64)+".part")
        f.writeBytes(a)
        stage()
        assertFalse(f.exists())
    }
    @Test fun truncatedFileStopsRetry() {
        val id=stage()
        files().single{it.extension=="ready"}.writeBytes(a)
        try { spool().retry(id,plan,0); fail() } catch (_:IllegalStateException) {}
    }
}
