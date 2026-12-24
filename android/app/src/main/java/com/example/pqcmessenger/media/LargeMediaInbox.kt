package com.example.pqcmessenger.media

import java.io.File
import java.io.RandomAccessFile
import java.security.MessageDigest
import java.nio.channels.OverlappingFileLockException

/** Local V2 ciphertext journal. Caller supplies a private no-backup directory,
 * authenticated manifest fields, and a live contact/grant check that throws on denial.
 * Blocking worker API. No server receipt or plaintext export is performed here. */
internal class LargeMediaInbox(privateDir:File, private val scope:String) {
    private val dir=File(privateDir,"pqcm-v2-in")
    init {
        require(scope.matches(Regex("[a-f0-9]{64}")))
        check(dir.mkdirs() || dir.isDirectory)
    }
    companion object {
        const val SCOPE_LIMIT=128L*1024*1024
        const val TOTAL_LIMIT=256L*1024*1024
        private val stored=Regex("[a-f0-9]{64}-[a-f0-9]{64}\\.(part|ready)")
        fun fits(total:Long, scoped:Long, free:Long, needed:Long):Boolean =
            needed in 0L..SCOPE_LIMIT && scoped in 0L..total &&
            total<=TOTAL_LIMIT-needed && scoped<=SCOPE_LIMIT-needed &&
            free>=LargeMediaSpool.FLOOR+needed
        private val busy=java.util.concurrent.atomic.AtomicBoolean()
    }
    // Non-waiting writer lease, separate from the outgoing store and the identity vault.
    private fun <T> writer(block:()->T):T {
        check(busy.compareAndSet(false,true)) { "Incoming transfer busy" }
        try {
            return RandomAccessFile(File(dir,"writer.lock"),"rw").use { file ->
                val lock=try { file.channel.tryLock() } catch (_:OverlappingFileLockException) { null }
                checkNotNull(lock) { "Incoming transfer busy" }
                try { block() } finally { lock.release() }
            }
        } finally { busy.set(false) }
    }
    private fun name(id:ByteArray):String {
        require(id.size==32 && id.any { it.toInt()!=0 })
        return scope+"-"+id.joinToString("") { "%02x".format(it.toInt() and 255) }
    }

    /** Fetch returns sealed bytes for that index. A retry authenticates the existing
     * prefix first. A cached result is also verified again before it is returned. */
    fun receive(ctx:MediaContext,root:ByteArray,kind:LargeMediaKind,size:Long,
                expectedHash:ByteArray,guard:()->Unit,fetch:(Int)->ByteArray):Int = writer {
        val plan=LargeMediaPlan(kind,size)
        require(expectedHash.size==32 && root.size==32)
        val expected=expectedHash.copyOf()
        val key=name(ctx.transferId)
        val part=File(dir,"$key.part")
        val ready=File(dir,"$key.ready")
        val complete=ready.exists()
        val budget=LargeMediaSpool.bytes(plan)
        guard()
        if (complete) {
            check(ready.isFile && ready.length()==budget && !part.exists())
        } else {
            val files=checkNotNull(dir.listFiles()).filter { stored.matches(it.name) }
            check(part.exists() || files.size<4096)
            val used=files.sumOf { it.length() }
            val local=files.filter { it.name.startsWith(scope+"-") }.sumOf { it.length() }
            check(fits(used,local,dir.usableSpace,budget-part.length())) { "Incoming quota" }
        }
        var fetched=0
        RandomAccessFile(if(complete) ready else part,if(complete) "r" else "rw").use { file ->
            // A new block is appended only once the codec has successfully opened it.
            var pending:ByteArray?=null
            fun persist() {
                val bytes=pending ?: return
                guard()
                check(!complete && file.filePointer==file.length())
                check(dir.usableSpace>=LargeMediaSpool.FLOOR+bytes.size)
                file.write(bytes)
                file.fd.sync()
                pending=null
            }
            val hash=LargeMediaCodec.verify(ctx,root,kind,size,guard) { index ->
                persist()
                val length=plan.length(index)+MediaLimits.TAG
                val remaining=file.length()-file.filePointer
                if (remaining>=length) {
                    ByteArray(length).also { file.readFully(it) }
                } else {
                    check(!complete)
                    // A torn final write is not a checkpoint.
                    if (remaining>0) file.setLength(file.filePointer)
                    guard()
                    val sealed=fetch(index)
                    guard()
                    require(sealed.size==length)
                    sealed.copyOf().also { pending=it; fetched++ }
                }
            }
            check(MessageDigest.isEqual(hash,expected)) { "Incoming digest mismatch" }
            persist()
            check(file.length()==budget && file.filePointer==budget)
        }
        guard()
        if (!complete) check(!ready.exists() && part.renameTo(ready))
        fetched
    }

    /** Explicit cancellation/expiry only. A completed file cannot be removed here. */
    fun discardPartial(id:ByteArray) = writer {
        val file=File(dir,name(id)+".part")
        check(!file.exists() || file.delete())
    }
}
