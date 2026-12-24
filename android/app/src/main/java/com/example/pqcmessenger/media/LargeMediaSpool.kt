package com.example.pqcmessenger.media

import java.io.File
import java.io.FileOutputStream
import java.io.InputStream
import java.io.RandomAccessFile

/** Outgoing V2 only. Supply app noBackupFilesDir and a contact/revision scope hash.
 * Blocking worker API. Never perform network I/O while holding the writer lease. */
internal class LargeMediaSpool(privateDir: File, private val scope: String) {
    private val dir=File(privateDir,"pqcm-v2-out")
    init {
        require(scope.matches(Regex("[a-f0-9]{64}")))
        check(dir.mkdirs() || dir.isDirectory)
    }

    companion object {
        const val BUDGET=256L*1024*1024
        const val FLOOR=64L*1024*1024
        private val ready=Regex("[a-f0-9]{64}-[a-f0-9]{64}\\.ready")
        private val part=Regex("[a-f0-9]{64}-[a-f0-9]{64}\\.part")
        private val monitor=Any()
        fun bytes(p:LargeMediaPlan)=p.size+p.count.toLong()*MediaLimits.TAG
        fun fits(used:Long,free:Long,p:LargeMediaPlan):Boolean =
            used in 0L..(BUDGET-bytes(p)) && free >= FLOOR+bytes(p)
    }

    private fun path(id:ByteArray, suffix:String):File {
        require(id.size==32 && id.any { it.toInt()!=0 })
        return File(dir,scope+"-"+id.joinToString(""){"%02x".format(it.toInt() and 255)}+suffix)
    }

    private fun <T> exclusive(action:(RandomAccessFile)->T):T = synchronized(monitor) {
        RandomAccessFile(File(dir,"reserved.ids"),"rw").use { ledger ->
            val lock=checkNotNull(ledger.channel.tryLock()) { "V2 writer busy" }
            try { action(ledger) } finally { lock.release() }
        }
    }

    fun stage(sender:ByteArray,recipient:ByteArray,root:ByteArray,kind:LargeMediaKind,
              size:Long,input:InputStream,active:()->Unit):ByteArray {
        val plan=LargeMediaPlan(kind,size)
        return exclusive { ledger ->
            active()
            val files=checkNotNull(dir.listFiles())
            // Only the lease holder may discard unpublished fragments after interruption.
            for(f in files) if(part.matches(f.name)) check(f.isFile && f.delete())
            val stored=files.filter { ready.matches(it.name) }
            check(stored.size<4096 && fits(stored.sumOf { it.length() },dir.usableSpace,plan)) { "V2 quota" }
            var temp:File?=null
            var output:FileOutputStream?=null
            try {
                val sink=object:LargeMediaCodec.Staging {
                    private lateinit var target:File
                    private var next=0
                    override fun reserve(id:ByteArray) {
                        target=path(id,".ready")
                        check(!target.exists())
                        check(ledger.length()%32L==0L && ledger.length()<32L*65536)
                        val previous=ByteArray(32)
                        while(ledger.filePointer<ledger.length()) {
                            ledger.readFully(previous)
                            check(!previous.contentEquals(id))
                        }
                        ledger.write(id)
                        ledger.fd.sync()
                        val f=path(id,".part")
                        check(f.createNewFile())
                        temp=f
                        output=FileOutputStream(f)
                    }
                    override fun put(index:Int,sealed:ByteArray) {
                        check(index==next && sealed.size==plan.length(index)+MediaLimits.TAG)
                        check(dir.usableSpace>=FLOOR+sealed.size)
                        checkNotNull(output).write(sealed)
                        next++
                    }
                    override fun commit() {
                        check(next==plan.count)
                        checkNotNull(output).apply { fd.sync(); close() }
                        output=null
                        val f=checkNotNull(temp)
                        check(f.length()==bytes(plan))
                        active()
                        check(!target.exists() && f.renameTo(target))
                        temp=null
                    }
                    override fun abort() { /* outer finally also covers reserve failure */ }
                }
                LargeMediaCodec.stage(sender,recipient,root,kind,size,input,sink,active)
            } finally {
                try { output?.close() } finally { temp?.let { check(it.delete() || !it.exists()) } }
            }
        }
    }

    /** Verify all saved chunks before constructing retry requests. Caller supplies current
     * trusted metadata; the grant must be rechecked separately before every network call. */
    fun verify(sender:ByteArray,recipient:ByteArray,root:ByteArray,kind:LargeMediaKind,
               size:Long,id:ByteArray,active:()->Unit):ByteArray {
        val p=LargeMediaPlan(kind,size)
        val ctx=MediaContext(sender,recipient,id)
        return RandomAccessFile(path(ctx.transferId,".ready"),"r").use { file ->
            check(file.length()==bytes(p))
            LargeMediaCodec.verify(ctx,root,kind,size,active) { i ->
                ByteArray(p.length(i)+MediaLimits.TAG).also { file.readFully(it) }
            }
        }
    }

    /** Same ciphertext on retry. Never recreate the encoder for a saved ID. */
    fun retry(id:ByteArray,plan:LargeMediaPlan,index:Int):LargeMediaWire.Request {
        val snapshot=id.copyOf()
        val n=plan.length(index)+MediaLimits.TAG
        return RandomAccessFile(path(snapshot,".ready"),"r").use { file ->
            check(file.length()==bytes(plan))
            file.seek(index.toLong()*(MediaLimits.CHUNK+MediaLimits.TAG))
            val sealed=ByteArray(n)
            file.readFully(sealed)
            LargeMediaWire(snapshot,plan).put(index,sealed)
        }
    }

    /** Only after verified receipt or explicit cancellation. Preserve ID history. */
    fun release(id:ByteArray) = exclusive {
        val file=path(id,".ready")
        check(!file.exists() || file.delete())
    }
}
