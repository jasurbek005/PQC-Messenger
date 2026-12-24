package com.example.pqcmessenger.media

import java.nio.ByteBuffer

/** V2 status body only. Never infer delivery or consent from a server bitmap. */
internal object LargeMediaProgress {
    private const val MAGIC = 0x504d5302
    fun missing(plan: LargeMediaPlan, transfer: ByteArray, body: ByteArray): List<Int> {
        require(transfer.size == 32 && transfer.any { it.toInt() != 0 })
        require(body.size == 42 + plan.bitmapBytes)
        val src = ByteBuffer.wrap(body.copyOf())
        require(src.int == MAGIC)
        val id = ByteArray(32)
        src.get(id)
        require(id.contentEquals(transfer))
        require(src.int.toLong() == plan.size && src.short.toInt() == plan.count)
        val bits = ByteArray(plan.bitmapBytes)
        src.get(bits)
        return plan.missing(bits)
    }
}
