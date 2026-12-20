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
                    val type = ImagePreviewPolicy.format(bytes, n, mime)
                    signal.throwIfCanceled()
                    return consume(bytes, n, type)
                } finally {
                    bytes.fill(0)
                }
            } finally {
                slot.release()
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

        fun received(bytes: ByteArray, type: String): ImagePreview {
            check(slot.tryAcquire())
            try {
                val actual = ImagePreviewPolicy.format(bytes,bytes.size,type)
                return decode(bytes,bytes.size,actual,CancellationSignal())
            } finally { slot.release() }
        }

        private fun decode(bytes: ByteArray, n: Int, type: String, signal: CancellationSignal): ImagePreview {
                val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
                BitmapFactory.decodeByteArray(bytes, 0, n, bounds)
                require(bounds.outMimeType == type)
                val sample = ImagePreviewPolicy.sample(bounds.outWidth, bounds.outHeight)
                signal.throwIfCanceled()
                val options = BitmapFactory.Options().apply {
                    inSampleSize = sample
                    inScaled = false
                    inPreferredConfig = Bitmap.Config.ARGB_8888
                }
                val image = requireNotNull(BitmapFactory.decodeByteArray(bytes, 0, n, options))
                if (signal.isCanceled || image.width !in 1..ImagePreviewPolicy.EDGE ||
                    image.height !in 1..ImagePreviewPolicy.EDGE || image.allocationByteCount > 1048576) {
                    image.recycle()
                    throw IllegalArgumentException()
                }
                return ImagePreview(image, n, bounds.outWidth, bounds.outHeight, PreviewBinding(bytes,n,type))
            }
    }
}
