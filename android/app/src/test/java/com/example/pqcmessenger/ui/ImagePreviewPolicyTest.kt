package com.example.pqcmessenger.ui

import java.io.ByteArrayInputStream
import java.io.InputStream
import org.junit.Assert.*
import org.junit.Test

class ImagePreviewPolicyTest {
    private val policy = ImagePreviewPolicy
    private val jpeg = byteArrayOf(-1,-40,-1,1,-1,-39)
    private val png = byteArrayOf(-119,80,78,71,13,10,26,10,0,0,0,0,73,69,78,68,-82,66,96,-126)
    private fun reject(block: () -> Unit) {
        try { block(); fail("Expected rejection") } catch (_: IllegalArgumentException) {}
    }

    @Test fun signatureAndTypeAgree() {
        assertEquals("image/jpeg", policy.format(jpeg,jpeg.size,"IMAGE/JPEG"))
        assertEquals("image/png", policy.format(png,png.size,null))
        reject { policy.format(jpeg,jpeg.size,"image/png") }
        reject { policy.format(png,png.size,"text/html") }
    }

    @Test fun incompleteOrUnknownContainer() {
        reject { policy.format(jpeg,jpeg.size-1,null) }
        reject { policy.format(png,png.size-1,null) }
        reject { policy.format(ByteArray(24),24,null) }
        reject { policy.format(jpeg,Int.MAX_VALUE,null) }
    }

    @Test fun boundedInput() {
        val out = ByteArray(policy.LIMIT+1)
        assertEquals(policy.LIMIT,policy.read(ByteArrayInputStream(ByteArray(policy.LIMIT)),out) {})
        val big = ByteArrayInputStream(ByteArray(policy.LIMIT+100))
        reject { policy.read(big,out) {} }
        assertEquals(99,big.available())
        reject { policy.read(ByteArrayInputStream(byteArrayOf()),out) {} }
    }

    @Test fun zeroReadCannotSpin() {
        val stalled = object : InputStream() {
            override fun read() = -1
            override fun read(b: ByteArray, off: Int, len: Int) = 0
        }
        reject { policy.read(stalled,ByteArray(policy.LIMIT+1)) {} }
    }

    @Test fun cancellationStopsBeforeRead() {
        val input = ByteArrayInputStream(jpeg)
        reject { policy.read(input,ByteArray(policy.LIMIT+1)) { require(false) } }
        assertEquals(jpeg.size,input.available())
    }

    @Test fun dimensionsAndScaling() {
        assertEquals(1,policy.sample(384,384))
        assertEquals(2,policy.sample(385,1))
        assertEquals(16,policy.sample(4000,3000))
        assertEquals(32,policy.sample(1,8192))
        reject { policy.sample(4000,3001) }
        reject { policy.sample(8193,1) }
        reject { policy.sample(0,384) }
        reject { policy.sample(Int.MAX_VALUE,Int.MAX_VALUE) }
    }
}
