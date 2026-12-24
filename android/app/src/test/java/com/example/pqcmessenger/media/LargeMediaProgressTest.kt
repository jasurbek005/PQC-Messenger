package com.example.pqcmessenger.media

import org.junit.Assert.*
import org.junit.Test

class LargeMediaProgressTest {
    private val plan = LargeMediaPlan(LargeMediaKind.VIDEO,104857600)
    private val id = ByteArray(32){7}
    private val body = "504d5302070707070707070707070707070707070707070707070707070707070707070706400000032001800100000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000080".chunked(2).map { it.toInt(16).toByte() }.toByteArray()
    @Test fun serverVector() {
        val missing = LargeMediaProgress.missing(plan,id,body)
        assertEquals((0..799).filterNot { it in listOf(0,15,16,799) },missing)
    }
    @Test(expected=IllegalArgumentException::class)
    fun differentTransfer() { LargeMediaProgress.missing(plan,ByteArray(32){8},body) }
    @Test(expected=IllegalArgumentException::class)
    fun wrongVersion() { body[3]=1; LargeMediaProgress.missing(plan,id,body) }
    @Test(expected=IllegalArgumentException::class)
    fun wrongSize() { body[39]=1; LargeMediaProgress.missing(plan,id,body) }
    @Test(expected=IllegalArgumentException::class)
    fun wrongCount() { body[41]=0; LargeMediaProgress.missing(plan,id,body) }
    @Test(expected=IllegalArgumentException::class)
    fun truncated() { LargeMediaProgress.missing(plan,id,body.copyOf(141)) }
    @Test(expected=IllegalArgumentException::class)
    fun extraBytes() { LargeMediaProgress.missing(plan,id,body.copyOf(143)) }
}
