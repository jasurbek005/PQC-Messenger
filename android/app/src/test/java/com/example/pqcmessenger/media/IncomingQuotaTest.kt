package com.example.pqcmessenger.media

import org.junit.Test
import org.junit.Assert.*

class IncomingQuotaTest {
    private val p = MediaStoragePolicy
    private val max = MediaLimits.MAX_FILE
    private val slot = p.reserveBytes(max).toLong()
    private val cap = p.INCOMING_SCOPE_BUDGET.toLong()
    private val pool = p.BUDGET - slot

    @Test fun exactScopeBoundary() { p.checkIncoming(cap,cap-slot,max) }
    @Test(expected = MediaStoragePolicy.IncomingLimit::class)
    fun scopeOverOneByte() { p.checkIncoming(cap,cap-slot+1,max) }
    @Test fun exactPoolBoundary() { p.checkIncoming(pool-slot,0,max) }
    @Test(expected = MediaStoragePolicy.IncomingLimit::class)
    fun outgoingSlotProtected() { p.checkIncoming(pool-slot+1,0,max) }
    @Test(expected = MediaStoragePolicy.IncomingLimit::class)
    fun includesSealingOverhead() { p.checkIncoming(cap,cap-max,max) }
    @Test(expected = IllegalArgumentException::class)
    fun invalidSize() { p.checkIncoming(0,0,max+1) }
    @Test(expected = IllegalArgumentException::class)
    fun inconsistentTotals() { p.checkIncoming(10,11,1) }
    @Test(expected = MediaStoragePolicy.IncomingLimit::class)
    fun largeTotalsCannotWrap() { p.checkIncoming(Long.MAX_VALUE,0,1) }
    @Test fun otherScopeCanStillReceive() { p.checkIncoming(cap,0,max) }
    @Test fun smallerItemCanFitAfterDeferral() {
        val used = cap - p.reserveBytes(300)
        try {
            p.checkIncoming(used,used,301)
            fail("larger item should be deferred")
        } catch (_: MediaStoragePolicy.IncomingLimit) {
            p.checkIncoming(used,used,300)
        }
    }
}
