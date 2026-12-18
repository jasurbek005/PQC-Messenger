package com.example.pqcmessenger.crypto

import java.util.UUID
import com.google.zxing.*
import com.google.zxing.common.HybridBinarizer
import com.google.zxing.qrcode.QRCodeReader
import com.google.zxing.qrcode.QRCodeWriter
import com.google.zxing.qrcode.decoder.ErrorCorrectionLevel

/** Four fixed-size, alphanumeric QR frames. The digest groups frames, it grants no trust. */
internal object PeerQr {
    const val COUNT = 4
    private const val PART = HybridIdentity.PUBLIC_KEY_SIZE / COUNT
    private val pattern = Regex("PQCI1:([0-9A-F]{64}):([1-4]):([0-9A-F]{992})")
    private const val HEX = "0123456789ABCDEF"

    fun frames(key: ByteArray): List<String> {
        val fingerprint = IdentityVault.fingerprint(key).uppercase()
        return List(COUNT) { index ->
            buildString {
                append("PQCI1:$fingerprint:${index + 1}:")
                repeat(PART) {
                    val n = key[index * PART + it].toInt() and 255
                    append(HEX[n ushr 4])
                    append(HEX[n and 15])
                }
            }
        }
    }

    const val SIDE = 720

    // Choose an encoding that the same detector can locate before displaying it.
    fun render(frame: String): IntArray {
        for (mask in -1..7) {
            val hints = mutableMapOf<EncodeHintType, Any>(
                EncodeHintType.ERROR_CORRECTION to ErrorCorrectionLevel.M)
            if (mask >= 0) hints[EncodeHintType.QR_MASK_PATTERN] = mask
            val qr = QRCodeWriter().encode(frame, BarcodeFormat.QR_CODE, SIDE, SIDE, hints)
            val pixels = IntArray(SIDE * SIDE) {
                if (qr[it % SIDE, it / SIDE]) -0x1000000 else -1
            }
            val source = RGBLuminanceSource(SIDE, SIDE, pixels)
            try {
                val read = QRCodeReader().decode(BinaryBitmap(HybridBinarizer(source)),
                    mapOf(DecodeHintType.TRY_HARDER to true))
                if (read.text == frame) return pixels
            } catch (_: ReaderException) {
                // Try the next standard QR mask.
            }
        }
        error("Could not render a readable QR")
    }

    fun card(key: ByteArray): String = "PQCI1:" + IdentityVault.fingerprint(key).uppercase() +
        ":" + frames(key).joinToString("") { it.substringAfterLast(':') }

    fun fromText(local: String, text: String): Candidate {
        require(text.length == 4039 && text.startsWith("PQCI1:") && text[70] == ':')
        val collector = Collector(local)
        text.substring(71).chunked(PART * 2).forEachIndexed { i, part ->
            collector.accept(text.substring(0, 71) + (i + 1) + ":" + part)
        }
        return collector.finish()
    }

    class Collector(private val local: String) {
        private val parts = arrayOfNulls<String>(COUNT)
        private var digest: String? = null
        val progress get() = parts.count { it != null }

        fun accept(text: String) {
            require(text.length == 1065)
            val (_, hash, number, part) = requireNotNull(pattern.matchEntire(text)).groupValues
            require(hash.lowercase() != local && (digest == null || digest == hash))
            val i = number.toInt() - 1
            require(parts[i] == null || parts[i] == part)
            digest = hash
            parts[i] = part
        }

        fun finish(): Candidate {
            check(progress == COUNT)
            val raw = ByteArray(HybridIdentity.PUBLIC_KEY_SIZE) { i ->
                val s = checkNotNull(parts[i / PART])
                val j = 2 * (i % PART)
                ((HEX.indexOf(s[j]) shl 4) or HEX.indexOf(s[j + 1])).toByte()
            }
            require(IdentityVault.fingerprint(raw).uppercase() == digest)
            HybridIdentity().decodePublicKey(raw)
            return Candidate(local, raw)
        }
    }

    class Candidate internal constructor(private val local: String, raw: ByteArray) {
        private val key = raw.copyOf()
        val fingerprint = IdentityVault.fingerprint(key)

        fun confirm(vault: IdentityVault, verified: String): IdentityVault.Pin {
            require(verified == fingerprint && verified != local)
            check(IdentityVault.fingerprint(vault.publicKey()) == local)
            return vault.knownPeer(key) ?: vault.enroll(UUID.randomUUID(), key, verified)
        }
    }
}
