package com.example.pqcmessenger.crypto

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import java.io.File
import java.security.KeyStore
import java.util.UUID
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class LanHistoryTest {
    @Test fun separateHistoryKeyAndNoReplacementAfterLoss() {
        val ctx = ApplicationProvider.getApplicationContext<Context>()
        val id = UUID.randomUUID()
        val identity = "pqcm_test_$id"
        val history = "pqcm_history_test_$id"
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        check(!store.containsAlias(identity) && !store.containsAlias(history))
        try {
            val vault = AndroidIdentityVault.openWithAlias(ctx, identity)
            vault.provision()
            val peer = HybridIdentity().run { encodePublicKey(generateKeyPair().publicKey) }
            val pin = vault.enroll(UUID.randomUUID(), peer, IdentityVault.fingerprint(peer))
            fun open() = AndroidLanHistory.isolated(ctx, pin, id)
            check(open().load().isEmpty())
            open().append(true, "Salom 🔐")
            open().append(false, "Javob")
            check(open().load().map { it.text } == listOf("Salom 🔐", "Javob"))
            store.deleteEntry(history)
            check(runCatching { open().load() }.isFailure)
            check(runCatching { open().append(true, "blocked") }.isFailure)
            check(!store.containsAlias(history))
            vault.requireCurrent(pin)
        } finally {
            for (alias in listOf(identity, history)) {
                if (store.containsAlias(alias)) store.deleteEntry(alias)
                File(ctx.noBackupFilesDir, alias).deleteRecursively()
            }
        }
    }
}
