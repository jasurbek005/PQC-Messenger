package com.example.pqcmessenger.media

internal object ReceivedImage {
    fun supported(mime: String) = mime == "image/jpeg" || mime == "image/png"

    /** Never hand partial or unverified plaintext to a bitmap decoder. */
    fun <T> read(reader: MediaReceiver, chunks: List<ByteArray>, render: (ByteArray,String) -> T): T {
        require(supported(reader.manifest.mime))
        return readFile(reader,chunks) { data,meta -> render(data,meta.mime) }
    }

    fun <T> readFile(reader: MediaReceiver, chunks: List<ByteArray>, render: (ByteArray,MediaManifest) -> T): T {
        val meta = reader.manifest
        require(chunks.size == meta.count)
        val bytes = ByteArray(meta.size)
        try {
            var offset = 0
            chunks.forEachIndexed { index, sealed ->
                val part = reader.openChunk(index,sealed)
                try {
                    part.copyInto(bytes,offset)
                    offset += part.size
                } finally { part.fill(0) }
            }
            check(offset == bytes.size)
            reader.finish()
            return render(bytes,meta)
        } finally { bytes.fill(0) }
    }
}
