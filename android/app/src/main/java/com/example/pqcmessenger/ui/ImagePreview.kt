package com.example.pqcmessenger.ui

import android.content.ContentResolver
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import android.os.CancellationSignal
import java.util.concurrent.Semaphore

/** A single bounded snapshot for header inspection and thumbnail decoding. */
internal class ImagePreview(val bitmap: Bitmap, val size: Int, val width: Int, val height: Int) {
    companion object {
        private val slot = Semaphore(1)

        fun load(resolver: ContentResolver, uri: Uri, signal: CancellationSignal): ImagePreview {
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
                    return ImagePreview(image, n, bounds.outWidth, bounds.outHeight)
                } finally {
                    bytes.fill(0)
                }
            } finally {
                slot.release()
            }
        }
    }
}
