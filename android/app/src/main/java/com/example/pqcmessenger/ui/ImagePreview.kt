package com.example.pqcmessenger.ui

import android.content.ContentResolver
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import android.os.CancellationSignal
import java.util.concurrent.Semaphore

/** A single bounded snapshot for header inspection and thumbnail decoding. */
internal class ImagePreview(val bitmap: Bitmap, val size: Int, val width: Int, val height: Int, val binding: PreviewBinding) {
    companion object {
        private val slot = Semaphore(1)

        private fun <T> snapshot(resolver: ContentResolver, uri: Uri, signal: CancellationSignal,
                                 document: Boolean = false,
                                 consume: (ByteArray, Int, String) -> T): T {
            check(slot.tryAcquire())
            try {
                val bytes = ByteArray(ImagePreviewPolicy.LIMIT + 1)
                try {
                    signal.throwIfCanceled()
                    val mime = resolver.getType(uri)
                    signal.throwIfCanceled()
                    val fd = requireNotNull(resolver.openAssetFileDescriptor(uri, "r", signal))
                    val n = fd.use {
                        require(it.length <= ImagePreviewPolicy.LIMIT)
                        it.createInputStream().use { stream ->
                            signal.setOnCancelListener { runCatching { stream.close() } }
                            try {
                                ImagePreviewPolicy.read(stream, bytes, signal::throwIfCanceled)
                            } finally {
                                signal.setOnCancelListener(null)
                            }
                        }
                    }
                    val type = if (document) "application/octet-stream" else ImagePreviewPolicy.format(bytes, n, mime)
                    signal.throwIfCanceled()
                    return consume(bytes, n, type)
                } finally {
                    bytes.fill(0)
                }
            } finally {
                slot.release()
            }
        }

        fun document(resolver: ContentResolver, uri: Uri, signal: CancellationSignal, name: String) =
            snapshot(resolver, uri, signal, true) { bytes, n, _ ->
                FileBinding(bytes, n, name)
            }

        fun prepareDocument(resolver: ContentResolver, uri: Uri, signal: CancellationSignal,
                            binding: FileBinding, store: com.example.pqcmessenger.crypto.MailStore): ByteArray =
            snapshot(resolver, uri, signal, true) { bytes, n, type ->
                check(binding.matches(bytes,n))
                signal.throwIfCanceled()
                java.io.ByteArrayInputStream(bytes,0,n).use {
                    store.prepareMediaUpload(it,type,binding.name)
                }
            }

        fun prepare(resolver: ContentResolver, uri: Uri, signal: CancellationSignal,
                    binding: PreviewBinding, store: com.example.pqcmessenger.crypto.MailStore): ByteArray =
            snapshot(resolver, uri, signal) { bytes, n, type ->
                check(binding.matches(bytes, n, type))
                signal.throwIfCanceled()
                java.io.ByteArrayInputStream(bytes, 0, n).use {
                    store.prepareMediaUpload(it, type, binding.filename)
                }
            }

        fun load(resolver: ContentResolver, uri: Uri, signal: CancellationSignal): ImagePreview =
            snapshot(resolver, uri, signal) { bytes, n, type ->
                decode(bytes,n,type,signal)
            }

        fun received(bytes: ByteArray, type: String?, large: Boolean = false): ImagePreview {
            check(slot.tryAcquire(2, java.util.concurrent.TimeUnit.SECONDS))
            try {
                val actual = ImagePreviewPolicy.format(bytes,bytes.size,type)
                return decode(bytes,bytes.size,actual,CancellationSignal(),large)
            } finally { slot.release() }
        }

        private fun decode(bytes: ByteArray, n: Int, type: String, signal: CancellationSignal, large: Boolean = false): ImagePreview {
                val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
                BitmapFactory.decodeByteArray(bytes, 0, n, bounds)
                require(bounds.outMimeType == type)
                var sample = ImagePreviewPolicy.sample(bounds.outWidth, bounds.outHeight)
                val edge = if (large) 1536 else ImagePreviewPolicy.EDGE
                if (large) sample = (sample / 4).coerceAtLeast(1)
                signal.throwIfCanceled()
                val options = BitmapFactory.Options().apply {
                    inSampleSize = sample
                    inScaled = false
                    inPreferredConfig = Bitmap.Config.ARGB_8888
                }
                val image = requireNotNull(BitmapFactory.decodeByteArray(bytes, 0, n, options))
                if (signal.isCanceled || image.width !in 1..edge ||
                    image.height !in 1..edge || image.allocationByteCount > (if (large) 10485760 else 1048576)) {
                    image.recycle()
                    throw IllegalArgumentException()
                }
                return ImagePreview(image, n, bounds.outWidth, bounds.outHeight, PreviewBinding(bytes,n,type))
            }
    }
}
