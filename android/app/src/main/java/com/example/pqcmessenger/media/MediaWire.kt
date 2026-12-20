package com.example.pqcmessenger.media

import java.nio.ByteBuffer

/** C3-C binary bodies only. Neither status nor proof is authenticated delivery.
 * Caller must bind to the current pin and verify sealed objects via MediaTransfers.
 * Keep credentials out of request plans. Wipe the finished frame after transport.
 */
internal object MediaWire {
    const val CAP = 143360
    private const val CHUNK = 131072
    private const val REQUEST = 0x50514d54
    private const val RESPONSE = 0x50514d52

    enum class Op(val code: Int) {
        CHALLENGE(1), DISCOVER(2), REPLY(3), POLL(4), RESERVE(10), PUT(11),
        COMMIT(12), STATUS(13), LIST(14), GET(15), COMPLETE(16), REJECT(17), CANCEL(18)
    }

    sealed class Result
    object Ack : Result()
    class Challenge(val id: ByteArray, val expiry: Long, val tag: ByteArray)
    class Discovery(val item: Challenge?) : Result()
    class Poll(val tag: ByteArray?) : Result()
    class Offer(val id: ByteArray, val expiry: Long, val size: Int, val manifest: ByteArray)
    class Inbox(val items: List<Offer>) : Result()
    class Chunk(val index: Int, val sealedBytes: ByteArray) : Result()
    class Status(val state: Int, val deadline: Long, val mask: Int, val proof: ByteArray?) : Result()

    private fun count(size: Int): Int {
        require(size in 1..2097152)
        return (size - 1) / CHUNK + 1
    }

    private fun ByteBuffer.u8() = get().toInt() and 255
    private fun ByteBuffer.u16() = short.toInt() and 65535
    private fun ByteBuffer.time() = long.also { require(it in 1L..9007199254740991L) }
    private fun ByteBuffer.takeBytes(n: Int): ByteArray {
        require(n in 0..remaining())
        return ByteArray(n).also { get(it) }
    }
    private fun ByteBuffer.key() = takeBytes(32).also { require(it.any { b -> b != 0.toByte() }) }
    private fun ByteBuffer.flag() = u8().also { require(it <= 1) } == 1

    class Plan private constructor(
        val op: Op, private val id: ByteArray, private val body: ByteArray,
        private val size: Int, private val index: Int
    ) {
        companion object {
            private fun make(op: Op, id: ByteArray, body: ByteArray = byteArrayOf(),
                             size: Int = 0, index: Int = -1): Plan {
                require(id.size == 32)
                val key = id.copyOf()
                require(key.all { it.toInt() == 0 } == (op == Op.LIST || op == Op.DISCOVER))
                return Plan(op, key, body, size, index)
            }
            fun discover() = make(Op.DISCOVER, ByteArray(32))
            fun list() = make(Op.LIST, ByteArray(32))
            fun poll(id: ByteArray) = make(Op.POLL, id)
            fun reject(id: ByteArray) = make(Op.REJECT, id)
            fun challenge(id: ByteArray, expiry: Long, tag: ByteArray): Plan {
                require(expiry in 1L..9007199254740991L && tag.size == 32)
                return make(Op.CHALLENGE, id, ByteBuffer.allocate(40).putLong(expiry).put(tag).array())
            }
            fun reply(id: ByteArray, tag: ByteArray): Plan {
                require(tag.size == 32)
                return make(Op.REPLY, id, tag.copyOf())
            }
            fun complete(id: ByteArray, proof: ByteArray): Plan {
                require(proof.size == 82)
                return make(Op.COMPLETE, id, proof.copyOf())
            }
            fun reserve(id: ByteArray, challenge: ByteArray, size: Int, manifest: ByteArray): Plan {
                require(challenge.size == 32 && challenge.any { it.toInt() != 0 })
                require(manifest.size in 66..444)
                val body = ByteBuffer.allocate(40 + manifest.size).put(challenge).putInt(size)
                    .putShort(count(size).toShort()).putShort(manifest.size.toShort()).put(manifest)
                return make(Op.RESERVE, id, body.array(), size)
            }
            fun status(op: Op, id: ByteArray, size: Int): Plan {
                require(op == Op.COMMIT || op == Op.STATUS || op == Op.CANCEL)
                count(size)
                return make(op, id, size = size)
            }
            private fun length(size: Int, index: Int): Int {
                require(index in 0 until count(size))
                return minOf(CHUNK, size - index * CHUNK) + 16
            }
            fun get(id: ByteArray, size: Int, index: Int): Plan {
                length(size, index)
                return make(Op.GET, id, ByteBuffer.allocate(2).putShort(index.toShort()).array(), size, index)
            }
            fun put(id: ByteArray, size: Int, index: Int, chunk: ByteArray): Plan {
                require(chunk.size == length(size, index))
                val bytes = ByteBuffer.allocate(2 + chunk.size).putShort(index.toShort()).put(chunk)
                return make(Op.PUT, id, bytes.array(), size, index)
            }
        }

        internal fun operationId(): ByteArray = id.copyOf()

        fun encode(reader: ByteArray, peerWriter: ByteArray): ByteArray {
            require(reader.size == 32 && peerWriter.size == 32)
            return ByteBuffer.allocate(102 + body.size).putInt(REQUEST).put(1).put(op.code.toByte())
                .put(reader).put(peerWriter).put(id).put(body).array()
        }

        /** Only for HTTP 200. Enforce CAP while reading from the network as well. */
        fun decode(bytes: ByteArray): Result {
            require(bytes.size in 38..CAP)
            val b = ByteBuffer.wrap(bytes)
            try {
                require(b.int == RESPONSE && b.u8() == 1 && b.u8() == op.code)
                require(b.takeBytes(32).contentEquals(id))
                val result = when (op) {
                    Op.CHALLENGE, Op.REPLY, Op.COMPLETE, Op.REJECT -> Ack
                    Op.DISCOVER -> Discovery(if (b.flag()) Challenge(b.key(), b.time(), b.takeBytes(32)) else null)
                    Op.POLL -> Poll(if (b.flag()) b.takeBytes(32) else null)
                    Op.LIST -> inbox(b)
                    Op.GET -> {
                        require(b.u16() == index)
                        Chunk(index, b.takeBytes(length(size, index)))
                    }
                    Op.RESERVE, Op.PUT, Op.COMMIT, Op.STATUS, Op.CANCEL -> {
                        val state = b.u8()
                        val deadline = b.time()
                        val mask = b.u16()
                        val full = (1 shl count(size)) - 1
                        require(when (state) {
                            2 -> mask in 1..full
                            3 -> mask == full
                            1, 4, 5, 6, 7 -> mask == 0
                            else -> false
                        })
                        Status(state, deadline, mask, if (state == 4) b.takeBytes(82) else null)
                    }
                }
                require(!b.hasRemaining())
                return result
            } catch (_: java.nio.BufferUnderflowException) {
                throw IllegalArgumentException("Truncated media response")
            }
        }

        private fun inbox(b: ByteBuffer): Inbox {
            val n = b.u8()
            require(n <= 2)
            val items = ArrayList<Offer>(n)
            repeat(n) {
                val key = b.key()
                val expires = b.time()
                val prior = items.lastOrNull()
                if (prior != null) {
                    val i = key.indices.firstOrNull { key[it] != prior.id[it] }
                    require(i != null)
                    require(expires > prior.expiry || (expires == prior.expiry &&
                        (key[i].toInt() and 255) > (prior.id[i].toInt() and 255)))
                }
                val length = b.int
                require(count(length) == b.u16())
                val m = b.u16()
                require(m in 66..444)
                items.add(Offer(key, expires, length, b.takeBytes(m)))
            }
            return Inbox(items)
        }
    }
}
