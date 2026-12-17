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
class DeviceIdentityTest {
    @Test fun isolatedKeystoreReopenAndKeyLoss() {
        val ctx = ApplicationProvider.getApplicationContext<Context>()
        val alias = "pqcm_test_" + UUID.randomUUID()
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        check(!store.containsAlias(alias))
        fun open() = AndroidIdentityVault.openWithAlias(ctx, alias)
        try {
            val identity = open().provision()
            check(open().publicKey().contentEquals(identity))
            val peer = HybridIdentity().run { encodePublicKey(generateKeyPair().publicKey) }
            val pin = open().enroll(UUID.randomUUID(), peer, IdentityVault.fingerprint(peer))
            open().start(pin).close()
            val revoked = open().revoke(pin)
            check(open().revokedSnapshot(pin.contact) == revoked)
            store.deleteEntry(alias)
            check(runCatching { open().publicKey() }.isFailure)
            check(runCatching { open().provision() }.isFailure)
            check(!store.containsAlias(alias))
        } finally {
            if (store.containsAlias(alias)) store.deleteEntry(alias)
            File(ctx.noBackupFilesDir, alias).deleteRecursively()
        }
    }
}
