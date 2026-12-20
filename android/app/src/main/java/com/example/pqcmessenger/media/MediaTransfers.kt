package com.example.pqcmessenger.media

import com.example.pqcmessenger.crypto.IdentityVault
import java.io.InputStream

/** Blocking worker API. Never hold vault or DB locks over provider reads/network calls. */
internal class MediaTransfers(
    private val vault: IdentityVault,
    private val pin: IdentityVault.Pin,
    private val storage: () -> MediaJournal,
    private val mailbox: (outgoing: Boolean) -> ByteArray
) {
    private val local = MediaStoragePolicy.fingerprint(pin.local)
    private val remote = MediaStoragePolicy.fingerprint(pin.peer)
    private val send = MediaScope(pin.contact, pin.revision, pin.local, pin.peer, MediaDirection.OUTGOING)
    private val receive = MediaScope(pin.contact, pin.revision, pin.local, pin.peer, MediaDirection.INCOMING)

    private fun <T> guarded(action: (MediaJournal) -> T): T {
        var result: Result<T>? = null
        vault.withCurrent(pin) { result = Result.success(action(storage())) }
        return checkNotNull(result).getOrThrow()
    }

    private fun <T> keyed(outgoing: Boolean, action: (ByteArray) -> T): T {
        val raw = mailbox(outgoing)
        try {
            require(raw.size == if (outgoing) 64 else 96)
            val root = raw.copyOfRange(raw.size - 32, raw.size)
            try { return action(root) } finally { root.fill(0) }
        } finally { raw.fill(0) }
    }

    private fun id(value: ByteArray): ByteArray {
        require(value.size == 32)
        return value.copyOf()
    }

    private fun receiver(t: ByteArray, manifest: ByteArray) = keyed(false) {
        MediaReceiver(MediaContext(remote, local, t), it, manifest)
    }

    fun prepare(input: InputStream, mime: String, filename: String): ByteArray {
        val t = MediaContext.newTransferId()
        val journal = guarded { it.reserveOutgoing(send, t); it }
        try {
            keyed(true) { MediaSender(MediaContext(local, remote, t), it) }.use { sender ->
                val chunks = MediaImport.encode(input, sender) { vault.requireCurrent(pin) }
                vault.requireCurrent(pin)
                val prepared = sender.finish(mime, filename)
                guarded { it.commitOutgoing(send, t, prepared, chunks) }
            }
        } catch (failure: Throwable) {
            // Cleanup only, also allowed after block. No read or publication.
            try { journal.discard(send, t) } catch (cleanup: Exception) { failure.addSuppressed(cleanup) }
            throw failure
        }
        return t.copyOf()
    }

    fun outgoing(transfer: ByteArray): MediaJournal.Snapshot {
        val t = id(transfer)
        return guarded {
            check(it.stage(send, t) == MediaStage.READY)
            it.snapshot(send, t)
        }
    }

    /** Scope and manifest must still match on restart, including a lost COMPLETE response. */
    internal fun downloadSink(now: () -> Long): MediaDownload.Sink = object : MediaDownload.Sink {
        override fun inspect(item: MediaWire.Offer): MediaManifest {
            vault.requireCurrent(pin)
            val metadata = keyed(false) { MediaSupport.inspect(item,remote,local,it,now()) }
            vault.requireCurrent(pin)
            return metadata
        }
        private fun stage(item: MediaWire.Offer): MediaStage? = guarded {
            it.incomingStage(receive,item.id,item.manifest)
        }
        override fun start(item: MediaWire.Offer): Int = when (stage(item)) {
            null, MediaStage.RECEIVING -> accept(item.id,item.manifest)
            MediaStage.READY, MediaStage.PROOF_READY -> MediaLimits.count(item.size)
            else -> error("Cannot resume this transfer")
        }
        override fun append(id: ByteArray, index: Int, bytes: ByteArray) =
            this@MediaTransfers.append(id,index,bytes)
        override fun complete(id: ByteArray) = this@MediaTransfers.complete(id)
        override fun canReject(item: MediaWire.Offer) = when (stage(item)) {
            null, MediaStage.RECEIVING -> true
            else -> false
        }
        override fun rejected(item: MediaWire.Offer) {
            if (stage(item) == MediaStage.RECEIVING) discard(item.id,MediaDirection.INCOMING)
        }
    }

    fun readyForUpload(transfer: ByteArray): Boolean =
        guarded { it.stage(send,id(transfer)) == MediaStage.READY }

    fun verifiedUpload(transfer: ByteArray): Pair<MediaJournal.Snapshot,Int> {
        val t = id(transfer)
        val saved = outgoing(t)
        val size = keyed(true) { MediaUpload.verify(MediaContext(local,remote,t),it,saved) }
        check(readyForUpload(t))
        return saved to size
    }

    /** Invoke only after explicit acceptance. Returns the next required index. */
    fun accept(transfer: ByteArray, body: ByteArray): Int {
        val t = id(transfer)
        MediaStoragePolicy.validateManifest(body)
        val manifest = body.copyOf()
        val size = receiver(t, manifest).use { it.manifest.size }
        return guarded { it.beginIncoming(receive, t, size, manifest).next }
    }

    /** Replay a bounded prefix so restart never trusts unauthenticated progress. */
    fun append(transfer: ByteArray, index: Int, body: ByteArray) {
        val t = id(transfer)
        require(index in 0 until MediaLimits.MAX_CHUNKS)
        require(body.size in 17..(MediaLimits.CHUNK + MediaLimits.TAG))
        val frozen = body.copyOf()
        val saved = guarded { it.snapshot(receive, t) }
        require(index <= saved.chunks.size)
        receiver(t, saved.manifest).use { reader ->
            for (i in 0 until index) reader.openChunk(i, saved.chunks[i]).fill(0)
            reader.openChunk(index, frozen).fill(0)
        }
        guarded { it.appendIncoming(receive, t, index, frozen) }
    }

    /** If proof reservation survived a crash, refuse regeneration even for identical bytes. */
    fun complete(transfer: ByteArray): ByteArray {
        val t = id(transfer)
        val stage = guarded { it.stage(receive, t) }
        if (stage == MediaStage.PROOF_READY) return guarded { checkNotNull(it.proof(receive, t)) }
        check(stage == MediaStage.RECEIVING || stage == MediaStage.READY)
        val saved = guarded { it.snapshot(receive, t) }
        val verified = receiver(t, saved.manifest).use { reader ->
            saved.chunks.forEachIndexed { i, bytes -> reader.openChunk(i, bytes).fill(0) }
            reader.finish()
        }
        guarded {
            if (stage == MediaStage.RECEIVING) it.commitVerified(receive, t)
            it.reserveProof(receive, t)
        }
        val proof = keyed(true) { verified.sealReceiptAfterDurableCommit(it) }
        return guarded {
            it.persistProof(receive, t, proof)
            checkNotNull(it.proof(receive, t))
        }
    }

    fun confirm(transfer: ByteArray, body: ByteArray) {
        val t = id(transfer)
        require(body.size == MediaStoragePolicy.PROOF_BYTES)
        val proof = body.copyOf()
        val saved = guarded { it.snapshot(send, t) }
        val context = MediaContext(local, remote, t)
        val original = keyed(true) { root ->
            MediaReceiver(context, root, saved.manifest).use { MediaPrepared(it.manifest, saved.manifest) }
        }
        keyed(false) { MediaReceipt.verify(context, it, original, proof) }
        guarded { it.delivered(send, t, proof) }
    }

    fun chatFiles(last: Long, offset: Int) = guarded { it.timeline(receive,send,last,offset) }
    fun markUpload(t: ByteArray, outcome: String) = guarded { it.recordOutcome(send,t,outcome) }

    fun <T> readChatFile(item: ChatAttachment, render: (ByteArray,MediaManifest) -> T): T {
        val t = MediaStoragePolicy.fingerprint(item.key)
        if (!item.outgoing) return readFile(t,render)
        val stages = setOf(MediaStage.READY,MediaStage.DELIVERED)
        val saved = guarded {
            check(it.stage(send,t) in stages)
            it.snapshot(send,t)
        }
        return keyed(true) { root ->
            MediaReceiver(MediaContext(local,remote,t),root,saved.manifest).use { reader ->
                ReceivedImage.readFile(reader,saved.chunks) { bytes,meta ->
                    vault.requireCurrent(pin)
                    val result = render(bytes,meta)
                    guarded { check(it.stage(send,t) in stages) }
                    result
                }
            }
        }
    }

    fun received(offset: Int) = guarded { it.received(receive,offset) }

    /** No network, state transitions or new receipts when reopening a local image. */
    fun <T> readReceived(transfer: ByteArray, render: (ByteArray,String) -> T): T =
        readFile(transfer) { bytes,meta ->
            require(ReceivedImage.supported(meta.mime))
            render(bytes,meta.mime)
        }

    fun <T> readFile(transfer: ByteArray, render: (ByteArray,MediaManifest) -> T): T {
        val t = id(transfer)
        val saved = guarded {
            check(it.stage(receive,t) == MediaStage.PROOF_READY)
            it.snapshot(receive,t)
        }
        return receiver(t,saved.manifest).use { reader ->
            ReceivedImage.readFile(reader,saved.chunks) { bytes,type ->
                vault.requireCurrent(pin)
                val result = render(bytes,type)
                guarded { check(it.stage(receive,t) == MediaStage.PROOF_READY) }
                result
            }
        }
    }

    fun isDelivered(transfer: ByteArray): Boolean {
        val t = id(transfer)
        return guarded { it.stage(send, t) == MediaStage.DELIVERED }
    }

    fun discard(transfer: ByteArray, direction: MediaDirection) {
        val t = id(transfer)
        guarded { it.discard(if (direction == MediaDirection.OUTGOING) send else receive, t) }
    }
}
