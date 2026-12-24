package com.example.pqcmessenger.crypto

import android.content.Context
import com.example.pqcmessenger.media.LargeMediaChannel
import com.example.pqcmessenger.media.MediaRecovery
import kotlinx.coroutines.ensureActive
import com.example.pqcmessenger.media.MediaDownload
import com.example.pqcmessenger.media.MediaUpload
import com.example.pqcmessenger.media.MediaDirection
import com.example.pqcmessenger.media.MediaHttps
import com.example.pqcmessenger.media.MediaGrants
import com.example.pqcmessenger.media.MediaStoragePolicy
import com.example.pqcmessenger.media.MediaWire
import android.database.sqlite.SQLiteDatabase
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import com.example.pqcmessenger.lan.InternetRelay
import java.io.File
import java.security.KeyStore
import java.security.MessageDigest
import java.security.SecureRandom
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec

internal fun shaMail(b: ByteArray): ByteArray = MessageDigest.getInstance("SHA-256").digest(b)
private val rng = SecureRandom()
private fun randomBytes(n: Int) = ByteArray(n).also { rng.nextBytes(it) }
private fun hex(b: ByteArray) = b.joinToString("") { "%02x".format(it.toInt() and 255) }

private fun seal(key: SecretKey, aad: ByteArray, plain: ByteArray): ByteArray {
    val c = Cipher.getInstance("AES/GCM/NoPadding")
    c.init(Cipher.ENCRYPT_MODE, key)
    check(c.iv.size == 12)
    c.updateAAD(aad)
    return c.iv + c.doFinal(plain)
}
private fun unseal(key: SecretKey, aad: ByteArray, box: ByteArray): ByteArray {
    require(box.size >= 28)
    val c = Cipher.getInstance("AES/GCM/NoPadding")
    c.init(Cipher.DECRYPT_MODE, key, GCMParameterSpec(128, box, 0, 12))
    c.updateAAD(aad)
    return c.doFinal(box, 12, box.size - 12)
}

internal object MailDisk {
    private const val alias = "pqcm_mail_v1"
    private lateinit var db: SQLiteDatabase
    private lateinit var key: SecretKey

    @Synchronized fun <T> use(context: Context, action: (SQLiteDatabase) -> T): T {
        if (!::db.isInitialized) {
            val file = File(context.noBackupFilesDir, "mail13.sqlite")
            val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
            key = if (store.containsAlias(alias)) {
                store.getKey(alias, null) as SecretKey
            } else {
                check(!file.exists())
                val gen = KeyGenerator.getInstance("AES", "AndroidKeyStore")
                gen.init(KeyGenParameterSpec.Builder(alias,
                    KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                    .setBlockModes("GCM").setEncryptionPaddings("NoPadding").setKeySize(256)
                    .setRandomizedEncryptionRequired(true).build())
                gen.generateKey()
            }
            db = SQLiteDatabase.openOrCreateDatabase(file, null).apply {
                execSQL("CREATE TABLE IF NOT EXISTS secrets(k TEXT PRIMARY KEY,v BLOB NOT NULL)")
                execSQL("""CREATE TABLE IF NOT EXISTS messages(
                    seq INTEGER PRIMARY KEY, thread TEXT NOT NULL, mid TEXT NOT NULL,
                    mine INTEGER NOT NULL, pending INTEGER NOT NULL, body BLOB,
                    UNIQUE(thread,mine,mid))""")
                execSQL("""CREATE TABLE IF NOT EXISTS mail_status(
                    thread TEXT NOT NULL, mine INTEGER NOT NULL, mid TEXT NOT NULL,
                    stage INTEGER NOT NULL, proof BLOB, PRIMARY KEY(thread,mine,mid))""")
            }
        }
        db.beginTransaction()
        try {
            val result = action(db)
            db.setTransactionSuccessful()
            return result
        } finally { db.endTransaction() }
    }

    fun read(db: SQLiteDatabase, name: String): ByteArray? =
        db.rawQuery("SELECT v FROM secrets WHERE k=?", arrayOf(name)).use {
            if (it.moveToFirst()) unseal(key, name.toByteArray(), it.getBlob(0)) else null
        }

    fun save(db: SQLiteDatabase, name: String, secret: ByteArray) {
        db.execSQL("INSERT OR REPLACE INTO secrets VALUES(?,?)",
            arrayOf(name, seal(key, name.toByteArray(), secret)))
    }

    fun permanent(code: String) = code.substringAfterLast('|').startsWith("13feed00")
    fun service(ctx: Context): String? = use(ctx) { read(it, "server")?.decodeToString() }
    fun remember(ctx: Context, code: String) = use(ctx) {
        InternetRelay.host(code)
        require(permanent(code))
        save(it, "server", code.toByteArray())
    }
}

internal class MailStore(private val ctx: Context, val pin: IdentityVault.Pin) {
    private val vault = AndroidIdentityVault.open(ctx)
    private val thread = "mail13/${pin.contact}/${pin.revision}/${pin.local}/${pin.peer}"
    private fun <T> current(action: (SQLiteDatabase) -> T): T {
        var result: Result<T>? = null
        vault.withCurrent(pin) { result = Result.success(MailDisk.use(ctx, action)) }
        return checkNotNull(result).getOrThrow()
    }

    // Each receiver retains the first 32 bytes. Only the write capability
    // and the independent payload key cross the confirmed PQCM channel.
    private fun own(db: SQLiteDatabase) = checkNotNull(MailDisk.read(db, "$thread/own"))
    private fun peer(db: SQLiteDatabase) = checkNotNull(MailDisk.read(db, "$thread/peer"))
    // The coordinator owns these fresh decrypted arrays and wipes them after use.
    fun media() = com.example.pqcmessenger.media.MediaTransfers(
        vault, pin, { com.example.pqcmessenger.media.AndroidMediaStorage.open(ctx) }
    ) { outgoing ->
        current { db -> if (outgoing) peer(db) else own(db) }
    }

    private fun <T> grants(action: (MediaGrants, SQLiteDatabase) -> T): T = current { db ->
        val key = "$thread/media-grants-v1"
        val saved = MailDisk.read(db,key)
        val ledger = try { MediaGrants(System.currentTimeMillis()/1000, saved) }
            finally { saved?.fill(0) }
        val result = action(ledger,db)
        val bytes = ledger.encode()
        try { MailDisk.save(db,key,bytes) } finally { bytes.fill(0) }
        result
    }

    private fun <T> route(db: SQLiteDatabase, outgoing: Boolean, action: (MediaGrants.Route) -> T): T {
        val mine = own(db)
        try {
            val remote = peer(db)
            try {
                return MediaGrants.Route(MediaStoragePolicy.fingerprint(pin.local),
                    MediaStoragePolicy.fingerprint(pin.peer),mine,remote,outgoing).use(action)
            } finally { remote.fill(0) }
        } finally { mine.fill(0) }
    }

    fun mediaPermissions(): MediaGrants.Permissions = current { db ->
        val saved = MailDisk.read(db,"$thread/media-grants-v1")
        try { MediaGrants(System.currentTimeMillis()/1000,saved).permissions() }
        finally { saved?.fill(0) }
    }

    fun initializeMediaForChat() = grants { ledger,_ -> ledger.initializeForChat() }

    fun mediaOptIn(value: Boolean) = grants { g,db ->
        g.optIn(value)
        updateLargeLedger(db) { it.optIn(value) }
        if (!value) db.execSQL("DELETE FROM secrets WHERE k=?",arrayOf("$thread/recovery-v1"))
    }
    fun mediaChallenge() = grants { g,db -> route(db,true) { g.start(it) } }
    fun mediaConfirm(q: ByteArray, reply: ByteArray) =
        grants { g,db -> route(db,true) { g.confirm(it,q,reply) } }
    fun mediaAnswer(challenge: MediaWire.Challenge) =
        grants { g,db -> route(db,false) { g.answer(it,challenge) } }
    fun mediaGrant(outgoing: Boolean) = grants { g,_ -> g.grant(outgoing) }

    /** Only after the user explicitly chooses to send. Caller owns the input stream.
     * Run on an IO worker. Persist the ticket before the first network operation.
     */
    fun prepareMediaUpload(input: java.io.InputStream, mime: String, filename: String): ByteArray {
        val grant = checkNotNull(mediaGrant(true))
        val transfers = media()
        val t = transfers.prepare(input,mime,filename)
        try {
            val ticket = MediaUpload.Ticket(t,grant.id,grant.until)
            grants { g,db ->
                check(ticket.matches(g.grant(true)))
                val bytes = ticket.encode()
                try { MailDisk.save(db,uploadKey(t),bytes) } finally { bytes.fill(0) }
            }
            return t
        } catch (failure: Throwable) {
            try { transfers.discard(t,MediaDirection.OUTGOING) }
            catch (e: Exception) { failure.addSuppressed(e) }
            throw failure
        }
    }

    /** Only for a newly prepared transfer that never entered uploadMedia. */
    fun discardUnsentImage(id: ByteArray) {
        media().discard(id,MediaDirection.OUTGOING)
        current { db -> db.execSQL("DELETE FROM secrets WHERE k=?",arrayOf(uploadKey(id))) }
    }

    private fun <T> recovery(action: (MediaRecovery,MediaGrants,Long) -> T): T = current { db ->
        val name = "$thread/recovery-v1"
        val raw = MailDisk.read(db,name)
        val state = MailDisk.read(db,"$thread/media-grants-v1")
        try {
            val now = System.currentTimeMillis()/1000
            val grants = MediaGrants(now,state)
            val queue = MediaRecovery(raw)
            queue.prune(now,grants::grant)
            val result = action(queue,grants,now)
            if (queue.items().isEmpty()) {
                if (raw != null) db.execSQL("DELETE FROM secrets WHERE k=?",arrayOf(name))
            } else {
                val bytes = queue.encode()
                try { if (!bytes.contentEquals(raw)) MailDisk.save(db,name,bytes) }
                finally { bytes.fill(0) }
            }
            result
        } finally { raw?.fill(0); state?.fill(0) }
    }

    private fun forgetRecovery(record: MediaRecovery.Item) = recovery { queue,_,_ -> queue.remove(record) }

    /** Caller explicitly starts a send. Merely preparing a file never enqueues it. */
    suspend fun uploadMedia(id: ByteArray, resume: Boolean, progress: (Int) -> Unit = {}): MediaUpload.Outcome {
        require(id.size == 32)
        val t = id.copyOf()
        return kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) {
            MediaRecovery.exclusive(t) { uploadOnce(t,resume,progress) }
        }
    }

    /** One pass per foreground relay connection. No retry of an unknown reservation. */
    suspend fun recoverMedia() {
        val pending = recovery { queue,_,_ -> queue.items() }
        for (item in pending) {
            kotlinx.coroutines.currentCoroutineContext().ensureActive()
            try {
                MediaRecovery.exclusive(item.id) {
                    if (!recovery { queue,_,_ -> queue.contains(item) }) return@exclusive
                    if (item.outgoing) uploadOnce(item.id,true)
                    else incomingMedia { grant,sink,now,allowed,ask ->
                        check(item.valid(now(),grant))
                        val invite = MediaDownload.Invitation.inspect(item.offer(),grant,now(),sink::inspect)
                        MediaDownload.decide(invite,MediaDownload.Decision.ACCEPT,grant,sink,now,allowed,ask)
                        forgetRecovery(item)
                    }
                }
            } catch (e: kotlinx.coroutines.CancellationException) { throw e }
            catch (e: MediaStoragePolicy.IncomingLimit) {
                // No chunk was requested. An inbox refresh can retry after space is available.
                if (item.outgoing) throw e
                forgetRecovery(item)
            }
            catch (e: MediaHttps.Failed) {
                if (e.status == 429 || e.status >= 500 || e.reason == MediaHttps.Failure.NETWORK) return
                if (e.status in listOf(404,409,410) || e.reason == MediaHttps.Failure.INVALID)
                    forgetRecovery(item)
            } catch (_: Exception) {
                // Storage, changed trust or integrity fault. Stop this pass without deleting data.
                return
            }
        }
    }

    private fun uploadKey(t: ByteArray) = "$thread/upload-v1/" + MediaStoragePolicy.id(t)

    /** No vault or SQLite lock spans a suspension. Uses reader and writer only. */
    private suspend fun uploadOnce(id: ByteArray, resume: Boolean, progress: (Int) -> Unit = {}): MediaUpload.Outcome {
        require(id.size == 32)
        val t = id.copyOf()
        return kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) {
            val ticket = grants { g,db ->
                val bytes = checkNotNull(MailDisk.read(db,uploadKey(t)))
                val saved = try { MediaUpload.Ticket.read(bytes) } finally { bytes.fill(0) }
                check(saved.id.contentEquals(t) && saved.matches(g.grant(true)))
                saved
            }
            val transfers = media()
            if (transfers.isDelivered(t)) {
                recovery { queue,_,_ -> queue.items().firstOrNull { it.outgoing && it.id.contentEquals(t) }?.let(queue::remove) }
                return@withContext MediaUpload.Outcome.DELIVERED
            }
            val (snapshot,size) = transfers.verifiedUpload(t)
            val server = checkNotNull(service())
            val (reader,writer) = mediaCredentials()
            try {
                fun allowed() = ticket.matches(mediaGrant(true)) && service() == server &&
                    transfers.readyForUpload(t)
                val record = recovery { queue,g,now ->
                    val grant = checkNotNull(g.grant(true))
                    check(ticket.matches(grant))
                    MediaRecovery.Item(t,grant,null,now).also(queue::add)
                }
                val result = MediaUpload.run(ticket,snapshot,size,resume,::allowed,{ System.currentTimeMillis()/1000 },
                    { plan,limit ->
                        val response = MediaHttps.exchange(plan,server,reader,writer,limit,::allowed)
                        if (response is MediaWire.Status && response.state == 2) {
                            val done = Integer.bitCount(response.mask)
                            if (done in 1..snapshot.chunks.size) progress(done * 100 / snapshot.chunks.size)
                        }
                        response
                    },
                    { proof -> transfers.confirm(t,proof) })
                // Display metadata must never change the outcome of a completed exchange.
                try { transfers.markUpload(t,result.name) } catch (_: Exception) { }
                if (result != MediaUpload.Outcome.STORED) forgetRecovery(record)
                result
            } finally { reader.fill(0); writer.fill(0) }
        }
    }

    /** One user-requested permission round. Never hold DB locks across HTTPS. */
    suspend fun refreshMediaPermissions() = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) {
        val server = checkNotNull(service())
        fun allowed() = mediaPermissions().enabled && service() == server
        check(allowed())
        val (reader,writer) = mediaCredentials()
        try {
            suspend fun ask(plan: MediaWire.Plan, expiry: Long) =
                MediaHttps.exchange(plan,server,reader,writer,expiry,::allowed)
            val outgoing = if (mediaGrant(true) == null) mediaChallenge() else null
            if (outgoing != null) {
                ask(MediaWire.Plan.challenge(outgoing.id,outgoing.expiry,outgoing.tag),outgoing.expiry)
            }
            val found = ask(MediaWire.Plan.discover(),System.currentTimeMillis()/1000 + 60) as MediaWire.Discovery
            found.item?.let { q ->
                check(allowed())
                val reply = mediaAnswer(q)
                try { ask(MediaWire.Plan.reply(q.id,reply),q.expiry) }
                finally { reply.fill(0) }
            }
            if (outgoing != null) {
                val answer = ask(MediaWire.Plan.poll(outgoing.id),outgoing.expiry) as MediaWire.Poll
                answer.tag?.let { tag ->
                    try { check(allowed()); mediaConfirm(outgoing.id,tag) }
                    finally { tag.fill(0) }
                }
            }
            mediaPermissions()
        } finally {
            reader.fill(0)
            writer.fill(0)
        }
    }

    private fun <T> updateLargeLedger(db:SQLiteDatabase, action:(MediaGrants)->T):T {
        val name="$thread/media-grants-v2"
        val raw=MailDisk.read(db,name)
        val ledger=try { MediaGrants(System.currentTimeMillis()/1000,raw,true) } finally { raw?.fill(0) }
        val result=action(ledger)
        val encoded=ledger.encode()
        try { MailDisk.save(db,name,encoded) } finally { encoded.fill(0) }
        return result
    }

    private fun <T> largeLedger(action:(MediaGrants,SQLiteDatabase)->T):T = current { db ->
        val raw=MailDisk.read(db,"$thread/media-grants-v1")
        try { check(MediaGrants(System.currentTimeMillis()/1000,raw).permissions().enabled) }
        finally { raw?.fill(0) }
        updateLargeLedger(db) { ledger ->
            check(ledger.initializeForChat().enabled)
            action(ledger,db)
        }
    }

    // Independent V2 negotiation. Called explicitly on a foreground IO worker only.
    fun refreshLargePermissions(active:()->Unit) {
        val server=checkNotNull(service())
        fun guard() { active(); check(service()==server && mediaPermissions().enabled) }
        guard()
        val (reader,writer)=mediaCredentials()
        try {
            fun ask(p:MediaWire.Plan,expiry:Long)=LargeMediaChannel.control(p,reader,writer) { frame ->
                MediaHttps.largePost(server,frame,{
                    guard()
                    check(System.currentTimeMillis()/1000 < expiry)
                })
            }
            val challenge=largeLedger { g,db ->
                if(g.grant(true)==null) route(db,true){ g.start(it) } else null
            }
            if(challenge!=null) ask(MediaWire.Plan.challenge(challenge.id,challenge.expiry,challenge.tag),challenge.expiry)
            val found=ask(MediaWire.Plan.discover(),System.currentTimeMillis()/1000+60) as MediaWire.Discovery
            found.item?.let { q ->
                guard()
                val reply=largeLedger { g,db -> route(db,false){ g.answer(it,q) } }
                try { ask(MediaWire.Plan.reply(q.id,reply),q.expiry) } finally { reply.fill(0) }
            }
            if(challenge!=null) {
                val poll=ask(MediaWire.Plan.poll(challenge.id),challenge.expiry) as MediaWire.Poll
                poll.tag?.let { answer ->
                    try {
                        guard()
                        largeLedger { g,db -> route(db,true){ g.confirm(it,challenge.id,answer) } }
                    } finally { answer.fill(0) }
                }
            }
        } finally { reader.fill(0); writer.fill(0) }
    }

    fun <T> withLargeChannel(outgoing:Boolean,active:()->Unit,action:(LargeMediaChannel)->T):T {
        active()
        val server=checkNotNull(service())
        val grant=largeLedger { g,_ -> checkNotNull(g.grant(outgoing)) }
        val (reader,writer)=mediaCredentials()
        return LargeMediaChannel(server,reader,writer,grant,outgoing) {
            active()
            check(service()==server && mediaPermissions().enabled)
            current { db ->
                val raw=MailDisk.read(db,"$thread/media-grants-v2")
                try { MediaGrants(System.currentTimeMillis()/1000,raw,true).grant(outgoing) }
                finally { raw?.fill(0) }
            }
        }.use(action)
    }

    private fun mediaCredentials() = current { db ->
        val mine = own(db)
        try {
            val other = peer(db)
            try {
                check(mine.size == 96 && other.size == 64)
                mine.copyOfRange(0,32) to other.copyOfRange(0,32)
            } finally { other.fill(0) }
        } finally { mine.fill(0) }
    }

    private suspend fun <T> incomingMedia(action: suspend (
        MediaGrants.Grant, MediaDownload.Sink, () -> Long, () -> Boolean,
        suspend (MediaWire.Plan,Long) -> MediaWire.Result
    ) -> T): T = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) {
        val grant = checkNotNull(mediaGrant(false))
        val server = checkNotNull(service())
        val (reader,writer) = mediaCredentials()
        try {
            fun now() = System.currentTimeMillis()/1000
            fun allowed(): Boolean {
                val fresh = mediaGrant(false) ?: return false
                return fresh.until == grant.until && fresh.id.contentEquals(grant.id) && service() == server
            }
            action(grant,media().downloadSink(::now),::now,::allowed) { plan,limit ->
                MediaHttps.exchange(plan,server,reader,writer,limit,::allowed)
            }
        } finally { reader.fill(0); writer.fill(0) }
    }

    suspend fun mediaInbox(): List<MediaDownload.Invitation> = incomingMedia { grant,sink,now,allowed,ask ->
        val inbox = ask(MediaWire.Plan.list(),grant.until) as MediaWire.Inbox
        val items = inbox.items.map { MediaDownload.Invitation.inspect(it,grant,now(),sink::inspect) }
        check(allowed() && items.all { now() < it.deadline })
        items
    }

    /** The foreground policy supplies the decision for this authenticated invitation. */
    suspend fun decideMedia(invite: MediaDownload.Invitation, decision: MediaDownload.Decision) =
        incomingMedia { grant,sink,now,allowed,ask ->
            MediaRecovery.exclusive(invite.id) {
                // Never remove recovery for an already completed, unacknowledged receipt.
                if (decision == MediaDownload.Decision.REJECT) {
                    check(allowed() && invite.matches(grant) && now() < invite.deadline)
                    check(sink.canReject(invite.snapshot()))
                }
                val record = recovery { queue,g,time ->
                    val fresh = checkNotNull(g.grant(false))
                    check(invite.matches(fresh))
                    val row = MediaRecovery.Item(invite.id,fresh,invite.snapshot(),time)
                    if (decision == MediaDownload.Decision.ACCEPT) queue.add(row)
                    else queue.items().firstOrNull { !it.outgoing && it.key == row.key }?.let(queue::remove)
                    row
                }
                try {
                    val result = MediaDownload.decide(invite,decision,grant,sink,now,allowed,ask)
                    forgetRecovery(record)
                    result
                } catch (limit: MediaStoragePolicy.IncomingLimit) {
                    forgetRecovery(record)
                    throw limit
                }
            }
        }

    fun offer(service: String): ByteArray = current { db ->
        require(MailDisk.permanent(service))
        val old = MailDisk.read(db, "$thread/server")?.decodeToString()
        require(old == null || InternetRelay.host(old) == InternetRelay.host(service))
        val existing = MailDisk.read(db, "$thread/own")
        check(old == null || existing != null)
        val raw = existing ?: randomBytes(96).also {
            MailDisk.save(db, "$thread/own", it)
        }
        byteArrayOf(0, 13) + raw.copyOfRange(32, 96)
    }
    fun accept(service: String, data: ByteArray) = current { db ->
        require(data.size == 66 && data[0].toInt() == 0 && data[1].toInt() == 13)
        val remote = data.copyOfRange(2, 66)
        val old = MailDisk.read(db, "$thread/peer")
        require(old == null || old.contentEquals(remote))
        require(!remote.copyOfRange(32,64).contentEquals(own(db).copyOfRange(64,96)))
        // Existing contacts have no marker. Replaying the same pairing must not create one.
        if (old == null) MailDisk.save(db,"$thread/background-first-v1",byteArrayOf(1))
        MailDisk.save(db, "$thread/peer", remote)
        MailDisk.save(db, "$thread/server", service.toByteArray())
    }
    fun service() = current { MailDisk.read(it, "$thread/server")?.decodeToString() }
    fun register() = current {
        val raw = own(it)
        byteArrayOf(1) + raw.copyOfRange(0,32) + shaMail(raw.copyOfRange(32,64))
    }
    private fun aad(mine: Boolean, id: String): ByteArray {
        val route = if (mine) "${pin.local}/${pin.peer}" else "${pin.peer}/${pin.local}"
        return "PQCM/mail/1/$route/$id".toByteArray()
    }

    private fun trim(db: SQLiteDatabase) {
        // Retain identifiers after pruning ciphertext to suppress future replays.
        db.execSQL("""UPDATE messages SET body=NULL WHERE thread=? AND pending=0 AND body IS NOT NULL
          AND seq NOT IN (SELECT seq FROM messages WHERE thread=? AND body IS NOT NULL
          ORDER BY seq DESC LIMIT 100)""", arrayOf(thread, thread))
    }

    fun enqueue(text: String) = current { db ->
        require(text.isNotBlank())
        val bytes = text.encodeToByteArray(throwOnInvalidSequence = true)
        try {
            require(bytes.size in 1..4096)
            db.rawQuery("SELECT COUNT(*) FROM messages WHERE thread=? AND pending=1",
                arrayOf(thread)).use { it.moveToFirst(); require(it.getInt(0) < 200) }
            val id = hex(randomBytes(16))
            val body = seal(SecretKeySpec(peer(db), 32, 32, "AES"), aad(true,id), bytes)
            db.execSQL("INSERT INTO messages(thread,mid,mine,pending,body) VALUES(?,?,1,1,?)",
                arrayOf(thread,id,body))
            trim(db)
        } finally { bytes.fill(0) }
    }

    class Outgoing(val id: String, val frame: ByteArray)
    fun next(): Outgoing? = current { db ->
        db.rawQuery("SELECT mid,body FROM messages WHERE thread=? AND pending=1 ORDER BY seq LIMIT 1",
            arrayOf(thread)).use {
            if (!it.moveToFirst()) null else {
                val id = it.getString(0)
                val mid = id.chunked(2).map { s -> s.toInt(16).toByte() }.toByteArray()
                Outgoing(id, byteArrayOf(2) + peer(db).copyOfRange(0,32) + mid + it.getBlob(1))
            }
        }
    }
    fun sent(id: String) = current { db ->
        db.execSQL("UPDATE messages SET pending=0 WHERE thread=? AND mine=1 AND mid=?", arrayOf(thread,id))
        trim(db)
    }
    private fun rawId(id: String) = id.chunked(2).map { it.toInt(16).toByte() }.toByteArray()
    private fun binding(sender: Boolean, id: String, digest: ByteArray) =
        "PQCM/receipt/1/".toByteArray() + aad(sender,id) + digest

    // The reverse direction key authenticates a statement about the original
    // message. State 1 is durable receipt, state 2 is onscreen display.
    private fun proof(db: SQLiteDatabase, id: String, body: ByteArray, stage: Int): ByteArray {
        val digest = shaMail(body)
        val tag = seal(SecretKeySpec(peer(db),32,32,"AES"), binding(false,id,digest),
            byteArrayOf(stage.toByte()))
        return byteArrayOf((stage+3).toByte()) + rawId(id) + digest + tag
    }

    fun claimFirstBackgroundSetup() = current { db ->
        val key = "$thread/background-first-v1"
        val pending = MailDisk.read(db,key)
        if (pending != null) db.execSQL("DELETE FROM secrets WHERE k=?",arrayOf(key))
        pending?.singleOrNull() == 1.toByte()
    }

    fun initializeReceiptsForChat() = current { db ->
        val key = "$thread/share"
        com.example.pqcmessenger.ChatDefaults.initialReceipts(MailDisk.read(db,key)) {
            MailDisk.save(db,key,byteArrayOf(1))
        }
    }

    fun shareRead() = current { MailDisk.read(it,"$thread/share")?.firstOrNull() == 1.toByte() }
    fun shareRead(enabled: Boolean) = current { db ->
        MailDisk.save(db,"$thread/share",byteArrayOf((if (enabled) 1 else 0).toByte()))
        if (!enabled) db.execSQL("DELETE FROM mail_status WHERE thread=? AND mine=0 AND proof IS NOT NULL",
            arrayOf(thread))
    }

    fun viewed(ids: Set<String>) = current { db ->
        if (MailDisk.read(db,"$thread/share")?.firstOrNull() == 1.toByte()) {
            for (id in ids) {
                db.rawQuery("""SELECT body FROM messages WHERE thread=? AND mine=0 AND mid=?
                    AND body IS NOT NULL AND NOT EXISTS(SELECT 1 FROM mail_status
                    WHERE thread=? AND mine=0 AND mid=?)""", arrayOf(thread,id,thread,id)).use {
                    if (it.moveToFirst()) {
                        val body = it.getBlob(0)
                        LanChat.receive(unseal(SecretKeySpec(own(db),64,32,"AES"),aad(false,id),body))
                        db.execSQL("INSERT INTO mail_status VALUES(?,0,?,2,?)",
                            arrayOf(thread,id,proof(db,id,body,2)))
                    }
                }
            }
        }
    }

    fun pendingRead(): Outgoing? = current { db ->
        db.rawQuery("""SELECT mid,proof FROM mail_status WHERE thread=? AND mine=0
            AND proof IS NOT NULL ORDER BY rowid LIMIT 1""", arrayOf(thread)).use {
            if (it.moveToFirst()) Outgoing(it.getString(0),it.getBlob(1)) else null
        }
    }
    fun readSent(id: String) = current { db ->
        db.execSQL("UPDATE mail_status SET proof=NULL WHERE thread=? AND mine=0 AND mid=?",arrayOf(thread,id))
    }

    fun pollProof() = current { byteArrayOf(6) + peer(it).copyOfRange(0,32) }
    fun applyProof(frame: ByteArray) = current { db ->
        require(frame.size == 78 && frame[0].toInt() == 6)
        val mid = frame.copyOfRange(1,17)
        val id = hex(mid)
        val digest = frame.copyOfRange(17,49)
        val tag = frame.copyOfRange(49,78)
        db.rawQuery("SELECT body FROM messages WHERE thread=? AND mine=1 AND mid=? AND body IS NOT NULL",
            arrayOf(thread,id)).use {
            if (it.moveToFirst() && shaMail(it.getBlob(0)).contentEquals(digest)) {
                val stage = try {
                    unseal(SecretKeySpec(own(db),64,32,"AES"),binding(true,id,digest),tag).single().toInt()
                } catch (_: javax.crypto.BadPaddingException) { 0 }
                if (stage in 1..2) {
                    db.execSQL("INSERT OR IGNORE INTO mail_status VALUES(?,1,?,0,NULL)",arrayOf(thread,id))
                    db.execSQL("UPDATE mail_status SET stage=max(stage,?) WHERE thread=? AND mine=1 AND mid=?",
                        arrayOf(stage,thread,id))
                    db.execSQL("UPDATE messages SET pending=0 WHERE thread=? AND mine=1 AND mid=?",arrayOf(thread,id))
                }
            }
        }
        byteArrayOf(7) + peer(db).copyOfRange(0,32) + mid + tag
    }

    class Receipt(val ack: ByteArray, val fresh: Boolean)
    fun receive(frame: ByteArray): Receipt = current { db ->
        require(frame.size in 46..4141 && frame[0].toInt() == 3)
        val mid = frame.copyOfRange(1,17)
        val id = hex(mid)
        val body = frame.copyOfRange(17,frame.size)
        LanChat.receive(unseal(SecretKeySpec(own(db),64,32,"AES"), aad(false,id),body))
        db.execSQL("INSERT OR IGNORE INTO messages(thread,mid,mine,pending,body) VALUES(?,?,0,0,?)",
            arrayOf(thread,id,body))
        val fresh = db.rawQuery("SELECT changes()", null).use {
            check(it.moveToFirst())
            it.getInt(0) == 1
        }
        trim(db)
        Receipt(proof(db,id,body,1), fresh)
    }
    class Row(val incoming: String?, val label: String, val text: String, val seen: Boolean, val sequence: Long = 0L)
    fun history(): List<Row> = current { db ->
        val outgoing = SecretKeySpec(peer(db),32,32,"AES")
        val incoming = SecretKeySpec(own(db),64,32,"AES")
        val rows = mutableListOf<Row>()
        db.rawQuery("""SELECT m.mid,m.mine,m.pending,m.body,coalesce(s.stage,0),m.seq
            FROM messages m LEFT JOIN mail_status s USING(thread,mine,mid)
            WHERE m.thread=? AND m.body IS NOT NULL
            ORDER BY seq DESC LIMIT 100""", arrayOf(thread)).use {
            while (it.moveToNext()) {
                val mine = it.getInt(1) == 1
                val stage = it.getInt(4)
                val prefix = when {
                    !mine -> "Kontakt"
                    stage == 2 -> "✓✓ Ko‘rildi"
                    stage == 1 -> "✓✓ Yetkazildi"
                    it.getInt(2) == 1 -> "◷ Navbatda"
                    else -> "✓ Server qabul qildi"
                }
                val plain = unseal(if (mine) outgoing else incoming, aad(mine,it.getString(0)),it.getBlob(3))
                rows.add(Row(if (mine || stage == 2) null else it.getString(0),prefix,LanChat.receive(plain),mine && stage == 2,it.getLong(5)))
            }
        }
        rows.reversed()
    }
}
