package com.example.pqcmessenger.media

import android.database.DatabaseErrorHandler
import android.database.sqlite.SQLiteDatabase
import java.io.Closeable
import java.io.File

/**
 * Private ciphertext ledger, not a trust/crypto API. Only the pin-gated
 * coordinator may call it, after authenticating incoming metadata/chunks.
 * No UI, network, or plaintext storage. One instance per process/database.
 */
internal class MediaJournal private constructor(private val db: SQLiteDatabase) : Closeable {
    internal data class Entry(val stage: MediaStage, val size: Int, val next: Int, val manifest: ByteArray?)
    internal data class Snapshot(val manifest: ByteArray, val chunks: List<ByteArray>)
    private val liveProofs = HashSet<String>()

    private fun <T> tx(action: () -> T): T {
        db.beginTransaction()
        try {
            val value = action()
            db.setTransactionSuccessful()
            return value
        } finally { db.endTransaction() }
    }

    private fun number(sql: String, vararg args: String): Long =
        db.rawQuery(sql, args).use { check(it.moveToFirst()); it.getLong(0) }

    private fun row(scope: MediaScope, id: String): Entry? =
        db.rawQuery("SELECT scope,stage,size,next,manifest FROM transfers WHERE id=?", arrayOf(id)).use {
            if (!it.moveToFirst()) null else {
                check(it.getString(0) == scope.hash) { "Media ID conflict" }
                Entry(MediaStage.valueOf(it.getString(1)), it.getInt(2), it.getInt(3),
                    if (it.isNull(4)) null else it.getBlob(4))
            }
        }

    private fun admit(scope: MediaScope, id: String, size: Int, manifest: ByteArray?, stage: MediaStage) {
        val reserved = MediaStoragePolicy.reserveBytes(size)
        check(row(scope, id) == null) { "Media ID already used" }
        check(number("SELECT COUNT(*) FROM transfers") < MediaStoragePolicy.MAX_IDS)
        check(number("SELECT COUNT(*) FROM transfers WHERE scope=?", scope.hash) < MediaStoragePolicy.MAX_SCOPE_IDS)
        check(number("SELECT COUNT(*) FROM transfers WHERE scope=? AND stage IN ('ENCODING','RECEIVING')",
            scope.hash) < MediaStoragePolicy.MAX_UNFINISHED)
        val total = number("SELECT COALESCE(SUM(reserved),0) FROM transfers")
        if (scope.direction == MediaDirection.INCOMING) {
            val scoped = number("SELECT COALESCE(SUM(reserved),0) FROM transfers WHERE scope=?",scope.hash)
            MediaStoragePolicy.checkIncoming(total,scoped,size)
        }
        check(total + reserved <= MediaStoragePolicy.BUDGET)
        db.execSQL("INSERT INTO transfers(id,scope,contact,stage,size,next,reserved,manifest) VALUES(?,?,?,?,?,0,?,?)",
            arrayOf(id, scope.hash, scope.contactHash, stage.name, size, reserved, manifest))
    }

    /** Must succeed before constructing MediaSender. Never reopen an ENCODING ID. */
    @Synchronized fun reserveOutgoing(scope: MediaScope, transferId: ByteArray) {
        require(scope.direction == MediaDirection.OUTGOING)
        tx { admit(scope, MediaStoragePolicy.id(transferId), MediaLimits.MAX_FILE, null, MediaStage.ENCODING) }
    }

    /** Atomically freeze exact ciphertext; ENCODING is abandoned on cold restart. */
    @Synchronized fun commitOutgoing(scope: MediaScope, transferId: ByteArray,
                                    prepared: MediaPrepared, chunks: List<ByteArray>) {
        require(scope.direction == MediaDirection.OUTGOING)
        val id = MediaStoragePolicy.id(transferId)
        val size = prepared.manifest.size
        val manifest = prepared.sealedManifest
        require(chunks.size == MediaLimits.count(size))
        chunks.forEachIndexed { i, bytes -> require(bytes.size == MediaStoragePolicy.sealedChunkLength(size, i)) }
        tx {
            check(row(scope, id)?.stage == MediaStage.ENCODING)
            chunks.forEachIndexed { i, bytes -> put(id, i, bytes) }
            db.execSQL("UPDATE transfers SET stage='READY',size=?,next=?,reserved=?,manifest=? WHERE id=?",
                arrayOf(size, chunks.size, MediaStoragePolicy.reserveBytes(size), manifest, id))
        }
    }

    @Synchronized fun incomingStage(scope: MediaScope, transferId: ByteArray,
                                    manifest: ByteArray): MediaStage? = tx {
        require(scope.direction == MediaDirection.INCOMING)
        val old = row(scope,MediaStoragePolicy.id(transferId)) ?: return@tx null
        check(old.manifest?.contentEquals(manifest) == true)
        old.stage
    }

    /** Caller MUST authenticate manifest under the correct route before admission. */
    @Synchronized fun beginIncoming(scope: MediaScope, transferId: ByteArray, size: Int, manifest: ByteArray): Entry {
        require(scope.direction == MediaDirection.INCOMING)
        MediaStoragePolicy.validateManifest(manifest)
        MediaLimits.count(size)
        val id = MediaStoragePolicy.id(transferId)
        return tx {
            val old = row(scope, id)
            if (old == null) {
                admit(scope, id, size, manifest, MediaStage.RECEIVING)
                checkNotNull(row(scope, id))
            } else {
                check(old.stage == MediaStage.RECEIVING && old.size == size &&
                    old.manifest?.contentEquals(manifest) == true) { "Media ID already used or conflict" }
                old
            }
        }
    }

    private fun put(id: String, index: Int, ciphertext: ByteArray) {
        db.execSQL("INSERT INTO chunks(id,idx,body) VALUES(?,?,?)", arrayOf(id, index, ciphertext))
    }

    private fun chunk(id: String, index: Int): ByteArray =
        db.rawQuery("SELECT body FROM chunks WHERE id=? AND idx=?", arrayOf(id, index.toString())).use {
            check(it.moveToFirst()); it.getBlob(0)
        }

    /** Caller MUST verify tag/order via MediaReceiver before appending. */
    @Synchronized fun appendIncoming(scope: MediaScope, transferId: ByteArray, index: Int, ciphertext: ByteArray) {
        require(scope.direction == MediaDirection.INCOMING)
        val id = MediaStoragePolicy.id(transferId)
        tx {
            val old = checkNotNull(row(scope, id))
            check(old.stage == MediaStage.RECEIVING)
            require(ciphertext.size == MediaStoragePolicy.sealedChunkLength(old.size, index))
            check(index <= old.next)
            if (index < old.next) check(chunk(id, index).contentEquals(ciphertext)) { "Media chunk conflict" }
            else {
                put(id, index, ciphertext)
                db.execSQL("UPDATE transfers SET next=next+1 WHERE id=?", arrayOf(id))
            }
        }
    }

    /** Snapshot supports replaying the verifier after restart. Never a plaintext preview. */
    @Synchronized fun snapshot(scope: MediaScope, transferId: ByteArray): Snapshot = tx {
        val id = MediaStoragePolicy.id(transferId)
        val old = checkNotNull(row(scope, id))
        check(old.stage !in setOf(MediaStage.ENCODING, MediaStage.TOMBSTONE))
        check(old.next in 0..MediaLimits.count(old.size))
        Snapshot(checkNotNull(old.manifest), List(old.next) { chunk(id, it) })
    }

    /** Trusted caller must have verified this immutable complete snapshot and current pin. */
    @Synchronized fun commitVerified(scope: MediaScope, transferId: ByteArray) {
        require(scope.direction == MediaDirection.INCOMING)
        val id = MediaStoragePolicy.id(transferId)
        tx {
            val old = checkNotNull(row(scope, id))
            check(old.stage == MediaStage.RECEIVING && old.next == MediaLimits.count(old.size))
            db.execSQL("UPDATE transfers SET stage='READY' WHERE id=?", arrayOf(id))
        }
    }

    /** Durable, one-way nonce reservation. A crash here intentionally loses the proof. */
    @Synchronized fun reserveProof(scope: MediaScope, transferId: ByteArray) {
        require(scope.direction == MediaDirection.INCOMING)
        val id = MediaStoragePolicy.id(transferId)
        tx {
            check(row(scope, id)?.stage == MediaStage.READY)
            db.execSQL("UPDATE transfers SET stage='PROOF_RESERVED' WHERE id=?", arrayOf(id))
        }
        check(liveProofs.add(id))
    }

    @Synchronized fun persistProof(scope: MediaScope, transferId: ByteArray, proof: ByteArray) {
        require(scope.direction == MediaDirection.INCOMING && proof.size == MediaStoragePolicy.PROOF_BYTES)
        val id = MediaStoragePolicy.id(transferId)
        tx {
            check(row(scope, id)?.stage == MediaStage.PROOF_RESERVED)
            check(liveProofs.remove(id)) { "Receipt reservation lost after restart" }
            db.execSQL("UPDATE transfers SET stage='PROOF_READY',proof=? WHERE id=?", arrayOf(proof, id))
        }
    }

    @Synchronized fun proof(scope: MediaScope, transferId: ByteArray): ByteArray? = tx {
        require(scope.direction == MediaDirection.INCOMING)
        val id = MediaStoragePolicy.id(transferId)
        if (row(scope, id)?.stage != MediaStage.PROOF_READY) null else
            db.rawQuery("SELECT proof FROM transfers WHERE id=?", arrayOf(id)).use {
                check(it.moveToFirst()); it.getBlob(0)
            }
    }

    /** Page only completed incoming transfers within this exact contact revision. */
    @Synchronized fun recordOutcome(scope: MediaScope, transfer: ByteArray, value: String) = tx {
        val key = MediaStoragePolicy.id(transfer)
        check(scope.direction == MediaDirection.OUTGOING)
        check(checkNotNull(row(scope,key)).stage in setOf(MediaStage.READY,MediaStage.DELIVERED))
        db.execSQL("INSERT OR IGNORE INTO chat_media(id) VALUES(?)",arrayOf(key))
        db.execSQL("UPDATE chat_media SET outcome=? WHERE id=?",arrayOf(value,key))
    }

    /** Anchor ciphertext references only, scoped to this contact and identity revision. */
    @Synchronized fun timeline(inbox: MediaScope, sent: MediaScope, last: Long, offset: Int): List<ChatAttachment> = tx {
        require(offset in 0..(2 * MediaStoragePolicy.MAX_SCOPE_IDS))
        require(inbox.direction == MediaDirection.INCOMING && sent.direction == MediaDirection.OUTGOING)
        val result = mutableListOf<ChatAttachment>()
        val fresh = mutableListOf<String>()
        db.rawQuery("""SELECT t.id,t.scope,t.stage,t.size,c.anchor,c.outcome
            FROM transfers t LEFT JOIN chat_media c ON t.id=c.id
            WHERE (t.scope=? AND t.stage='PROOF_READY')
               OR (t.scope=? AND t.stage IN ('READY','DELIVERED'))
            ORDER BY t.rowid DESC LIMIT 17 OFFSET ?""", arrayOf(inbox.hash,sent.hash,offset.toString())).use { cursor ->
            while (cursor.moveToNext()) {
                val id = cursor.getString(0)
                val anchor = if (cursor.isNull(4)) { fresh.add(id); last } else cursor.getLong(4)
                result.add(ChatAttachment(id,cursor.getString(1)==sent.hash,anchor,cursor.getInt(3),
                    cursor.getString(2)=="DELIVERED",cursor.getString(5)))
            }
        }
        for (id in fresh) {
            db.execSQL("INSERT OR IGNORE INTO chat_media(id) VALUES(?)",arrayOf(id))
            db.execSQL("UPDATE chat_media SET anchor=? WHERE id=? AND anchor IS NULL",arrayOf(last,id))
        }
        result.asReversed()
    }

    @Synchronized fun received(scope: MediaScope, offset: Int): List<Pair<ByteArray,Int>> = tx {
        require(scope.direction == MediaDirection.INCOMING && offset in 0 until MediaStoragePolicy.MAX_SCOPE_IDS)
        db.rawQuery("SELECT id,size FROM transfers WHERE scope=? AND stage='PROOF_READY' " +
            "ORDER BY rowid DESC LIMIT 13 OFFSET ?", arrayOf(scope.hash,offset.toString())).use { cursor ->
            val rows = mutableListOf<Pair<ByteArray,Int>>()
            while (cursor.moveToNext()) {
                val size = cursor.getInt(1)
                MediaLimits.count(size)
                rows.add(MediaStoragePolicy.fingerprint(cursor.getString(0)) to size)
            }
            rows
        }
    }

    @Synchronized fun stage(scope: MediaScope, transferId: ByteArray): MediaStage = tx {
        checkNotNull(row(scope, MediaStoragePolicy.id(transferId))).stage
    }

    /** Only after binding a valid reverse-direction proof to the stored manifest. */
    @Synchronized fun delivered(scope: MediaScope, transferId: ByteArray, proof: ByteArray) {
        require(scope.direction == MediaDirection.OUTGOING && proof.size == MediaStoragePolicy.PROOF_BYTES)
        val id = MediaStoragePolicy.id(transferId)
        tx {
            when (checkNotNull(row(scope, id)).stage) {
                MediaStage.READY -> db.execSQL("UPDATE transfers SET stage='DELIVERED',proof=? WHERE id=?",
                    arrayOf(proof, id))
                MediaStage.DELIVERED -> db.rawQuery("SELECT proof FROM transfers WHERE id=?", arrayOf(id)).use {
                    check(it.moveToFirst() && it.getBlob(0).contentEquals(proof))
                }
                else -> error("Transfer unavailable")
            }
        }
    }

    @Synchronized fun discard(scope: MediaScope, transferId: ByteArray) {
        val id = MediaStoragePolicy.id(transferId)
        tx { if (row(scope, id) != null) tombstone("id", id) }
    }

    /** Called only by the deletion hook once the vault is DELETING. */
    @Synchronized fun forgetContact(contact: java.util.UUID) {
        tx { tombstone("contact", MediaScope.contactHash(contact)) }
    }

    private fun tombstone(column: String, value: String) {
        check(column == "id" || column == "contact" || column == "stage")
        db.execSQL("DELETE FROM chat_media WHERE id IN (SELECT id FROM transfers WHERE $column=?)", arrayOf(value))
        db.execSQL("DELETE FROM chunks WHERE id IN (SELECT id FROM transfers WHERE $column=?)", arrayOf(value))
        db.execSQL("UPDATE transfers SET stage='TOMBSTONE',size=0,next=0,reserved=0,manifest=NULL,proof=NULL WHERE $column=?",
            arrayOf(value))
    }

    @Synchronized override fun close() = db.close()

    companion object {
        /** Only storage owner may open; do not recreate missing/corrupt production DB. */
        fun open(file: File, create: Boolean, marker: ByteArray, verifyMarker: (ByteArray) -> Unit): MediaJournal {
            check(file.exists() != create)
            val errorHandler = DatabaseErrorHandler { throw IllegalStateException("Media journal corruption; do not reset") }
            val db = if (create) SQLiteDatabase.openOrCreateDatabase(file.path, null, errorHandler)
                else SQLiteDatabase.openDatabase(file.path, null, SQLiteDatabase.OPEN_READWRITE, errorHandler)
            val journal = MediaJournal(db)
            try {
                db.disableWriteAheadLogging()
                db.execSQL("PRAGMA synchronous=FULL")
                db.execSQL("PRAGMA foreign_keys=ON")
                journal.tx {
                    if (create) {
                        db.execSQL("CREATE TABLE marker(v BLOB NOT NULL)")
                        db.execSQL("INSERT INTO marker VALUES(?)", arrayOf(marker))
                        db.execSQL("""CREATE TABLE transfers(id TEXT PRIMARY KEY NOT NULL, scope TEXT NOT NULL,
                            contact TEXT NOT NULL, stage TEXT NOT NULL, size INTEGER NOT NULL,
                            next INTEGER NOT NULL, reserved INTEGER NOT NULL, manifest BLOB, proof BLOB)""")
                        db.execSQL("CREATE INDEX scope_idx ON transfers(scope)")
                        db.execSQL("CREATE INDEX contact_idx ON transfers(contact)")
                        db.execSQL("""CREATE TABLE chunks(id TEXT NOT NULL REFERENCES transfers(id),
                            idx INTEGER NOT NULL, body BLOB NOT NULL, PRIMARY KEY(id,idx))""")
                    }
                    db.rawQuery("SELECT v FROM marker", null).use {
                        check(it.moveToFirst()); verifyMarker(it.getBlob(0)); check(!it.moveToNext())
                    }
                    db.execSQL("""CREATE TABLE IF NOT EXISTS chat_media(
                        id TEXT PRIMARY KEY NOT NULL REFERENCES transfers(id) ON DELETE CASCADE,
                        anchor INTEGER, outcome TEXT)""")
                    journal.tombstone("stage", MediaStage.ENCODING.name)
                }
                return journal
            } catch (failure: Throwable) {
                db.close()
                throw failure
            }
        }
    }
}
