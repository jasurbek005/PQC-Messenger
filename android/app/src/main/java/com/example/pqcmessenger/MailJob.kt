package com.example.pqcmessenger

import android.Manifest
import android.app.*
import android.app.job.*
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.PersistableBundle
import androidx.core.app.NotificationCompat
import com.example.pqcmessenger.crypto.*
import java.util.UUID
import kotlinx.coroutines.*
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock

/** Scheduler metadata contains only opaque local contact IDs and revisions. */
internal object MailJobs {
    private const val CHANNEL = "private_mail_13"
    private val slots = 13100..13111
    private val visible = mutableMapOf<UUID, Int>()
    private val foreground = mutableMapOf<UUID,MutableSet<Job>>()
    @Synchronized fun track(id: UUID, task: Job) {
        foreground.getOrPut(id) { mutableSetOf() }.add(task)
        task.invokeOnCompletion {
            synchronized(this) {
                foreground[id]?.remove(task)
                if (foreground[id]?.isEmpty() == true) foreground.remove(id)
            }
        }
    }
    @Synchronized fun stopContact(ctx: Context, pin: IdentityVault.Pin) {
        foreground.remove(pin.contact)?.toList()?.forEach { it.cancel() }
        workers.remove(pin.contact)?.cancel()
        configure(ctx,pin,false)
    }

    private val workers = mutableMapOf<UUID, Job>()
    private val locks = mutableMapOf<UUID, Mutex>()

    @Synchronized fun lock(id: UUID) = locks.getOrPut(id) { Mutex() }
    private fun scheduler(ctx: Context) = checkNotNull(ctx.getSystemService(JobScheduler::class.java))
    private fun manager(ctx: Context) = checkNotNull(ctx.getSystemService(NotificationManager::class.java))
    private fun jobs(ctx: Context) = scheduler(ctx).allPendingJobs.filter {
        it.id in slots && it.service == ComponentName(ctx, MailJob::class.java)
    }
    private fun find(ctx: Context, id: UUID) =
        jobs(ctx).firstOrNull { it.extras.getString("contact") == id.toString() }

    fun enabled(ctx: Context, pin: IdentityVault.Pin) =
        find(ctx, pin.contact)?.extras?.getLong("revision") == pin.revision

    @Synchronized fun configure(ctx: Context, pin: IdentityVault.Pin, enable: Boolean): Boolean {
        val id = pin.contact
        val previous = find(ctx, id)
        if (!enable) {
            previous?.let { scheduler(ctx).cancel(it.id) }
            workers.remove(id)?.cancel()
            manager(ctx).cancel(id.toString(), 13)
            return true
        }
        val slot = previous?.id ?: slots.firstOrNull { scheduler(ctx).getPendingJob(it) == null }
            ?: return false
        val data = PersistableBundle().apply {
            putString("contact", id.toString())
            putLong("revision", pin.revision)
        }
        val info = JobInfo.Builder(slot, ComponentName(ctx, MailJob::class.java))
            .setExtras(data).setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
            .setPersisted(true).setPeriodic(15 * 60_000L).build()
        return scheduler(ctx).schedule(info) == JobScheduler.RESULT_SUCCESS
    }

    @Synchronized fun enter(ctx: Context, id: UUID) {
        visible[id] = (visible[id] ?: 0) + 1
        workers.remove(id)?.cancel()
        manager(ctx).cancel(id.toString(), 13)
    }
    @Synchronized fun leave(id: UUID) {
        val count = (visible[id] ?: 1) - 1
        if (count == 0) visible.remove(id) else visible[id] = count
    }
    @Synchronized private fun claim(id: UUID, job: Job): Boolean {
        if (id in visible || id in workers) return false
        workers[id] = job
        return true
    }
    @Synchronized private fun release(id: UUID, job: Job) {
        if (workers[id] === job) workers.remove(id)
    }

    @Synchronized private fun notifyNew(ctx: Context, pin: IdentityVault.Pin, job: Job) {
        val id = pin.contact
        if (id in visible || workers[id] !== job || !job.isActive || !enabled(ctx,pin)) return
        if (Build.VERSION.SDK_INT >= 33 && ctx.checkSelfPermission(
                Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) return
        val nm = manager(ctx)
        if (!nm.areNotificationsEnabled()) return
        if (Build.VERSION.SDK_INT >= 26) {
            nm.createNotificationChannel(NotificationChannel(CHANNEL,
                "Shifrlangan suhbatlar", NotificationManager.IMPORTANCE_DEFAULT).apply {
                lockscreenVisibility = Notification.VISIBILITY_SECRET
            })
        }
        val target = Intent(ctx, MailActivity::class.java).apply {
            action = "com.example.pqcmessenger.MAIL.$id"
            putExtra("peer", id.toString())
            putExtra("revision", pin.revision)
            putExtra("identity", pin.peer)
        }
        val open = PendingIntent.getActivity(ctx, 0, target,
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val alert = NotificationCompat.Builder(ctx, CHANNEL)
            .setSmallIcon(R.drawable.ic_private_mail)
            .setContentTitle("PQC Messenger").setContentText("Yangi shifrlangan xabar")
            .setVisibility(NotificationCompat.VISIBILITY_SECRET)
            .setOnlyAlertOnce(true).setAutoCancel(true).setContentIntent(open).build()
        nm.notify(id.toString(), 13, alert)
    }

    suspend fun fetch(ctx: Context, params: JobParameters) = coroutineScope {
        val id = UUID.fromString(params.extras.getString("contact"))
        val job = currentCoroutineContext().job
        if (!claim(id, job)) return@coroutineScope
        try {
            lock(id).withLock {
                val pin = AndroidIdentityVault.open(ctx).snapshot(id)
                if (pin.revision != params.extras.getLong("revision") || !enabled(ctx,pin))
                    return@withLock
                val store = MailStore(ctx,pin)
                var alerted = false
                withTimeoutOrNull(60_000L) {
                    MailSync(store).run(status = {}, refresh = {}, background = true,
                        received = {
                            if (!alerted) {
                                alerted = true
                                try { notifyNew(ctx,pin,job) } catch (_: SecurityException) { }
                            }
                        })
                }
            }
        } finally { release(id,job) }
        Unit
    }
}

class MailJob : JobService() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private val running = mutableMapOf<Int,Job>()

    override fun onStartJob(params: JobParameters): Boolean {
        val id = params.jobId
        running.remove(id)?.cancel()
        val task = scope.launch(start = CoroutineStart.LAZY) {
            try {
                withContext(Dispatchers.IO) { MailJobs.fetch(applicationContext, params) }
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                // No plaintext or connection credentials in system logs.
            } finally {
                if (running[id] === coroutineContext.job) {
                    running.remove(id)
                    jobFinished(params, false)
                }
            }
        }
        running[id] = task
        task.start()
        return true
    }

    override fun onStopJob(params: JobParameters): Boolean {
        running.remove(params.jobId)?.cancel()
        return false
    }

    override fun onDestroy() {
        running.clear()
        scope.cancel()
        super.onDestroy()
    }
}
