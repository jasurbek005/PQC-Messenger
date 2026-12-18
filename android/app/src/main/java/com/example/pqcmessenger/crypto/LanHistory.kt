package com.example.pqcmessenger.crypto

import java.io.DataInputStream
import java.io.File
import java.io.FileOutputStream
import java.io.RandomAccessFile
import java.nio.ByteBuffer
import javax.crypto.Cipher
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/** Worker thread only. History never supplies session keys, counters or trust. */
internal class LanHistory(
    private val directory: File,
    private val vault: IdentityVault,
    private val pin: IdentityVault.Pin,
    private val key: (create: Boolean) -> SecretKey
) {
    data class Entry(val outgoing: Boolean, val time: Long, val text: String)

    companion object {
        const val LIMIT = 100
        private const val MAX_FILE = 12 + 16 + 4 + LIMIT * (13 + LanChat.MAX_TEXT_BYTES)
        private val lock = Any()

        fun forget(directory: File, contact: java.util.UUID) = synchronized(lock) {
            if (!directory.exists()) return@synchronized
            RandomAccessFile(File(directory, "history.lock"), "rw").use { handle ->
                val held = handle.channel.lock()
                try {
                    val match = Regex("$contact-[0-9]+[.]gcm([.]new)?")
                    for (item in checkNotNull(directory.listFiles())) {
                        if (match.matches(item.name)) check(item.delete())
                    }
                } finally { held.release() }
            }
        }
    }

    private val file = File(directory, "${pin.contact}-${pin.revision}.gcm")
    private val temp = File(directory, file.name + ".new")
    private val aad = "PQCM/history/v1/${pin.local}/${pin.peer}/${pin.contact}/${pin.revision}"
        .encodeToByteArray()

    private fun <T> exclusive(action: () -> T): T = synchronized(lock) {
        check(directory.isDirectory || directory.mkdirs() || directory.isDirectory)
        RandomAccessFile(File(directory, "history.lock"), "rw").use { handle ->
            val held = handle.channel.lock()
            try {
                vault.requireCurrent(pin)
                // Only a completed rename publishes a snapshot.
                if (temp.exists()) check(temp.delete())
                action()
            } finally {
                held.release()
            }
        }
    }

    private fun read(source: File, secret: SecretKey): List<Entry> {
        val size = source.length()
        require(size in 32L..MAX_FILE.toLong())
        val sealed = ByteArray(size.toInt())
        DataInputStream(source.inputStream()).use {
            it.readFully(sealed)
            check(it.read() == -1)
        }
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, secret, GCMParameterSpec(128, sealed, 0, 12))
        cipher.updateAAD(aad)
        val plain = cipher.doFinal(sealed, 12, sealed.size - 12)
        try {
            val input = ByteBuffer.wrap(plain)
            val count = input.int
            require(count in 1..LIMIT)
            return List(count) {
                val flag = input.get().toInt()
                require(flag in 0..1)
                val time = input.long
                val length = input.int
                require(length in 1..LanChat.MAX_TEXT_BYTES && length <= input.remaining())
                val bytes = ByteArray(length)
                input.get(bytes)
                Entry(flag == 1, time, LanChat.receive(bytes))
            }.also { check(!input.hasRemaining()) }
        } finally {
            plain.fill(0)
        }
    }

    fun load(): List<Entry> = exclusive {
        val entries = if (file.exists()) read(file, key(false)) else emptyList()
        vault.requireCurrent(pin)
        entries
    }

    fun append(outgoing: Boolean, text: String) = exclusive {
        require(text.length <= LanChat.MAX_TEXT_BYTES && text.isNotBlank())
        val exists = file.exists()
        val secret = key(!exists)
        val previous = if (exists) read(file, secret) else emptyList()
        val entries = previous.takeLast(LIMIT - 1) + Entry(outgoing, System.currentTimeMillis(), text)
        val plain = ByteBuffer.allocate(4 + entries.sumOf { 13 + minOf(it.text.length * 3, LanChat.MAX_TEXT_BYTES) })
        try {
            plain.putInt(entries.size)
            for (e in entries) {
                val bytes = e.text.encodeToByteArray(throwOnInvalidSequence = true)
                try {
                    require(bytes.size in 1..LanChat.MAX_TEXT_BYTES)
                    plain.put(if (e.outgoing) 1.toByte() else 0.toByte())
                        .putLong(e.time).putInt(bytes.size).put(bytes)
                } finally {
                    bytes.fill(0)
                }
            }
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.ENCRYPT_MODE, secret)
            cipher.updateAAD(aad)
            val iv = cipher.iv.copyOf()
            check(iv.size == 12)
            val sealed = cipher.doFinal(plain.array(), 0, plain.position())
            check(temp.createNewFile())
            try {
                FileOutputStream(temp).use {
                    it.write(iv)
                    it.write(sealed)
                    it.fd.sync()
                }
                check(read(temp, secret) == entries)
                vault.requireCurrent(pin)
                check(temp.renameTo(file))
            } finally {
                if (temp.exists()) temp.delete()
            }
        } finally {
            plain.array().fill(0)
        }
    }

    fun clear() = exclusive {
        if (file.exists()) check(file.delete())
    }
}
