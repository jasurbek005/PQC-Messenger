package com.example.pqcmessenger

import java.util.concurrent.CancellationException
import org.junit.Assert.assertEquals
import org.junit.Test

class ChatDefaultsTest {
    @Test fun bothEnabled() {
        assertEquals(ChatDefaults(true,true),ChatDefaults.enable({ true },{ true }))
    }
    @Test fun fullSchedulerDoesNotBlockReceipts() {
        assertEquals(ChatDefaults(false,true),ChatDefaults.enable({ false },{ true }))
    }
    @Test fun schedulerFailureIsIndependent() {
        assertEquals(ChatDefaults(false,true),ChatDefaults.enable({ error("scheduler") },{ true }))
    }
    @Test fun failedWriteKeepsBackground() {
        assertEquals(ChatDefaults(true,false),ChatDefaults.enable({ true },{ error("write") }))
    }
    @Test(expected = CancellationException::class)
    fun cancellationPropagates() {
        ChatDefaults.enable({ throw CancellationException() },{ true })
    }
}
