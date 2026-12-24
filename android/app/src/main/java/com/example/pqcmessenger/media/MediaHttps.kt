package com.example.pqcmessenger.media

import kotlinx.coroutines.*
import okhttp3.*
import java.io.IOException
import java.util.concurrent.TimeUnit.SECONDS
import javax.net.ssl.SSLException
import kotlin.random.Random

/** Dormant until the foreground coordinator supplies consent, current route and fixed expiry.
 * An exchange represents one foreground operation. Never interpret a status as a receipt.
 */
internal object MediaHttps {
    private const val TYPE = "application/octet-stream"
    private const val HOST = "zufswxmeinjbexahmhri.supabase.co"
    private const val PREFIX = "PQCN1|$HOST|"
    private val tokenPattern = Regex("13feed00[0-9a-f]{56}")
    private val binary = MediaType.parse(TYPE)!!
    private val active = mutableListOf<ByteArray>()
    private val client by lazy {
        OkHttpClient.Builder()
            .cookieJar(CookieJar.NO_COOKIES)
            .followRedirects(false).followSslRedirects(false)
            .retryOnConnectionFailure(false)
            .connectTimeout(10, SECONDS).writeTimeout(15, SECONDS)
            .readTimeout(15, SECONDS).callTimeout(30, SECONDS)
            .addNetworkInterceptor { chain ->
                val response = chain.proceed(chain.request())
                // Prevent OkHttp 3.14's implicit immediate 503 replay.
                if (response.code() == 503 && response.header("Retry-After")?.matches(Regex("0+")) == true)
                    response.newBuilder().header("Retry-After", "1").build()
                else response
            }.build()
    }

    enum class Failure { BUSY, INVALID, EXPIRED, DENIED, NETWORK, HTTP }
    class Failed(val reason: Failure, val status: Int = 0, val retrySeconds: Long = 0) :
        IOException(reason.name)

    private fun valid(ok: Boolean) { if (!ok) throw Failed(Failure.INVALID) }

    internal fun request(service: String, frame: ByteArray): Request {
        valid(service.length == PREFIX.length + 64 && service.startsWith(PREFIX))
        val token = service.substring(PREFIX.length)
        valid(tokenPattern.matches(token) && frame.size in 102..MediaWire.CAP)
        return Request.Builder().url("https://$HOST/functions/v1/pqc-media/v1")
            .header("Authorization", "Bearer $token")
            .header("Cache-Control", "no-store").header("Accept-Encoding", "identity")
            .header("Accept", TYPE).post(RequestBody.create(binary, frame)).build()
    }

    private fun Response.single(name: String): String? {
        val all = headers(name)
        valid(all.size <= 1)
        return all.firstOrNull()
    }

    internal fun parse(plan: MediaWire.Plan, response: Response): MediaWire.Result =
        readBounded(response,plan::decode)

    private fun <T> readBounded(response:Response, decode:(ByteArray)->T):T = response.use { r ->
        val code = r.code()
        valid(code in setOf(200,400,401,404,405,409,410,413,415,429) || code in 500..599)
        valid(r.single("Content-Encoding") == null)
        val limit = if (code == 200) MediaWire.CAP else 0
        val length = r.single("Content-Length")?.let {
            valid(it.matches(Regex("0|[1-9][0-9]{0,5}")))
            it.toInt().also { n -> valid(n <= limit) }
        }
        val transfer = r.single("Transfer-Encoding")
        valid(transfer == null || (length == null && transfer.equals("chunked", true)))
        if (code == 200) {
            valid(r.single("Content-Type").equals(TYPE, true))
            valid(r.headers("Cache-Control").any { h ->
                h.split(',').any { it.trim().equals("no-store",true) }
            })
        }
        val body = r.body() ?: throw Failed(Failure.INVALID)
        valid(body.contentLength() in -1L..limit.toLong())
        val source = body.source()
        val timeout = source.timeout()
        val end = System.nanoTime() + SECONDS.toNanos(15)
        if (!timeout.hasDeadline() || timeout.deadlineNanoTime() > end) timeout.deadlineNanoTime(end)
        val bytes = ByteArray(limit + 1)
        try {
            var n = 0
            while (true) {
                timeout.throwIfReached()
                val read = source.read(bytes, n, bytes.size - n)
                if (read == -1) break
                valid(read > 0 && read <= limit - n)
                n += read
            }
            valid(length == null || length == n)
            if (code != 200) {
                val seconds = r.single("Retry-After")?.let {
                    valid(it.matches(Regex("[0-9]{1,10}")))
                    it.toLong()
                } ?: 0L
                throw Failed(Failure.HTTP, code, seconds)
            }
            val packet = bytes.copyOf(n)
            try { decode(packet) }
            catch (_: IllegalArgumentException) { throw Failed(Failure.INVALID) }
            finally { packet.fill(0) }
        } finally { bytes.fill(0) }
    }

    internal fun largeRequest(service:String, frame:ByteArray):Request {
        valid(frame.size in 102..MediaWire.CAP && frame[4].toInt()==2)
        return request(service,frame).newBuilder()
            .url("https://$HOST/functions/v1/pqc-media-v2/v2").build()
    }

    /** Worker thread only. Retry only explicit backpressure, never ambiguous failures. */
    internal fun largePost(service:String, frame:ByteArray, guard:()->Unit,
                           pause:(Long)->Unit={ Thread.sleep(it) },
                           send:(Request)->Response={ client.newCall(it).execute() }):ByteArray {
        try {
            guard()
            val request=largeRequest(service,frame)
            for(attempt in 0..2) {
                guard()
                val reply=try {
                    readBounded(send(request)) { it.copyOf() }
                } catch(e:Failed) {
                    if(e.status!=429 || attempt==2 || e.retrySeconds !in 1L..60L) throw e
                    repeat(e.retrySeconds.toInt()) { guard(); pause(1000L) }
                    continue
                }
                try { guard(); return reply }
                catch(e:Throwable) { reply.fill(0); throw e }
            }
            throw Failed(Failure.NETWORK)
        } finally { frame.fill(0) }
    }

    private suspend fun post(plan: MediaWire.Plan, request: Request): MediaWire.Result = coroutineScope {
        val call = client.newCall(request)
        val job = async(Dispatchers.IO) {
            try { Result.success(parse(plan, call.execute())) }
            catch (e: Failed) { Result.failure(e) }
            catch (_: SSLException) { Result.failure(Failed(Failure.DENIED)) }
            catch (_: IOException) { Result.failure(Failed(Failure.NETWORK)) }
            catch (_: IllegalArgumentException) { Result.failure(Failed(Failure.INVALID)) }
        }
        try { job.await().getOrThrow() } finally { call.cancel() }
    }

    /** checkAllowed must recheck the same confirmed pin, active opt-in and route on each call.
     * No database lock may be held by the caller across this method.
     */
    suspend fun exchange(plan: MediaWire.Plan, service: String, reader: ByteArray,
                         peerWriter: ByteArray, expiry: Long,
                         checkAllowed: () -> Boolean): MediaWire.Result = withContext(Dispatchers.IO) {
        run(plan, service, reader, peerWriter, expiry, checkAllowed,
            { System.currentTimeMillis() / 1000 }, { delay(it * 1000) }, ::post)
    }

    internal suspend fun run(plan: MediaWire.Plan, service: String, reader: ByteArray,
        peerWriter: ByteArray, expiry: Long, allowed: () -> Boolean, now: () -> Long,
        pause: suspend (Long) -> Unit, send: suspend (MediaWire.Plan, Request) -> MediaWire.Result
    ): MediaWire.Result {
        val key = plan.operationId()
        synchronized(active) {
            if (active.size >= 2 || active.any { it.contentEquals(key) }) throw Failed(Failure.BUSY)
            active.add(key)
        }
        try {
            fun guard() {
                if (!allowed()) throw Failed(Failure.DENIED)
                if (now() >= expiry) throw Failed(Failure.EXPIRED)
            }
            currentCoroutineContext().ensureActive()
            guard()
            val frame = plan.encode(reader, peerWriter)
            try {
                val req = request(service, frame)
                for (attempt in 0..5) {
                    currentCoroutineContext().ensureActive()
                    guard()
                    try {
                        val result = send(plan, req)
                        currentCoroutineContext().ensureActive()
                        guard()
                        return result
                    } catch (e: Failed) {
                        val retry = e.reason == Failure.NETWORK ||
                            (e.reason == Failure.HTTP && (e.status == 429 || e.status in 500..599))
                        if (!retry || attempt == 5 || e.retrySeconds > 60) throw e
                        val wait = maxOf(e.retrySeconds, Random.nextLong(1, minOf(60L, 4L shl attempt) + 1))
                        if (expiry - now() <= wait) throw Failed(Failure.EXPIRED)
                        pause(wait)
                    }
                }
                throw Failed(Failure.NETWORK)
            } finally { frame.fill(0) }
        } finally {
            synchronized(active) { active.remove(key) }
            key.fill(0)
        }
    }
}
