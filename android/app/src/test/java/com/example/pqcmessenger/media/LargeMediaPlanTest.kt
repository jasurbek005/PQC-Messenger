package com.example.pqcmessenger.media

import org.junit.Test
import org.junit.Assert.*
import java.io.InputStream
import java.util.concurrent.CancellationException

class LargeMediaPlanTest {
    private fun plan(n: Long) = LargeMediaPlan(LargeMediaKind.VIDEO,n)
    private fun rejects(f: () -> Unit) {
        try { f(); fail("Must reject") } catch (_: IllegalArgumentException) {}
    }
    @Test fun exactCaps() {
        val limits = listOf(15,25,50,100)
        LargeMediaKind.values().forEachIndexed { i,k ->
            val n = limits[i]*1048576L
            assertEquals(limits[i]*8,LargeMediaPlan(k,n).count)
            rejects { LargeMediaPlan(k,n+1) }
        }
    }
    @Test fun invalidSizes() { for (n in listOf(-1L,0L,Long.MAX_VALUE)) rejects { plan(n) } }
    @Test fun tail() {
        val p = plan(2097153)
        assertEquals(1,p.length(16))
        rejects { p.length(17) }
        rejects { p.length(-1) }
    }
    @Test fun fullProgress() {
        val p = plan(104857600)
        assertEquals(100,p.bitmapBytes)
        assertTrue(p.missing(ByteArray(100){ (-1).toByte() }).isEmpty())
        assertEquals(800,p.missing(ByteArray(100)).size)
    }
    @Test fun progressAbove16() {
        assertEquals(listOf(16),plan(2097153).missing(byteArrayOf(-1,-1,0)))
        assertEquals(listOf(799),plan(104857600).missing(ByteArray(100){ if(it==99) 127 else -1 }))
    }
    @Test fun noncanonicalProgress() {
        rejects { plan(1).missing(byteArrayOf(2)) }
        rejects { plan(104857600).missing(ByteArray(2)) }
    }
    @Test fun truncated() { rejects { plan(2).stream(byteArrayOf(1).inputStream(),{}) { _,_,_-> fail() } } }
    @Test fun excess() { rejects { plan(1).stream(byteArrayOf(1,2).inputStream(),{}) { _,_,_-> fail() } } }
    @Test fun cancellationWipes() {
        var saved: ByteArray? = null
        try {
            plan(1).stream(byteArrayOf(5).inputStream(),{}) { _,b,_-> saved=b; throw CancellationException() }
            fail()
        } catch (_: CancellationException) {}
        assertTrue(requireNotNull(saved).all { it.toInt()==0 })
    }
    @Test fun stream100MiB() {
        val p = plan(104857600)
        var remaining=p.size
        val source = object: InputStream() {
            override fun read(): Int = if(remaining==0L) -1 else error("Unexpected single read")
            override fun read(b:ByteArray,off:Int,len:Int): Int {
                val n=minOf(remaining.toInt(),len,8191)
                b.fill(7,off,off+n)
                remaining-=n
                return n
            }
        }
        var next=0
        var first: ByteArray?=null
        p.stream(source,{}) { i,b,n ->
            if(i==0) first=b
            assertSame(first,b)
            assertEquals(next++,i)
            assertEquals(131072,n)
            assertEquals(7,b[n-1].toInt())
        }
        assertEquals(800,next)
        assertEquals(0L,remaining)
    }
}
