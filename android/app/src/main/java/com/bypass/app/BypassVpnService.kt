package com.bypass.app

import android.content.Intent
import android.net.VpnService
import android.os.ParcelFileDescriptor
import android.util.Log
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import hev.htproxy.TProxyService
import java.io.File
import java.util.concurrent.Executors

/**
 * Yalnızca sahte-IP aralığını (198.18.0.0/15) ve sanal DNS adresini tüne yönlendirir; diğer tüm trafik normal
 * ağdan gider. Süreç ölürse VPN düşer ve Android normale döner (kendiliğinden geri alma).
 *
 * DOĞRULANMADI: Bu ortamda derlenmedi/çalıştırılmadı. Ön plan hizmeti (foreground service) bilerek eklenmedi
 * (Android 14 tür/izin gereksinimleri doğrulanmadı); arka planda sistem tarafından sonlandırılabilir.
 */
class BypassVpnService : VpnService() {
    private var tun: ParcelFileDescriptor? = null

    // Python başlatma 15 sn'ye kadar bekleyebilir: ana thread'de çalışırsa ANR olur.
    // Tüm başlat/durdur işleri tek bir arka plan thread'inde sırayla yürür.
    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            worker.execute { stopTunnel(); stopSelf(startId) }
        } else {
            worker.execute { if (!isRunning) startTunnel(startId) }
        }
        return START_NOT_STICKY
    }

    private fun startTunnel(startId: Int) {
        try {
            if (!Python.isStarted()) Python.start(AndroidPlatform(applicationContext))
            val port = Python.getInstance().getModule("bypass_mobile")
                .callAttr("start", false, "auto").toInt()

            val builder = Builder()
                .setSession("Bypass")
                .setMtu(TunnelConfig.MTU)
                .addAddress(TunnelConfig.TUN_ADDR, 32)
                .addDnsServer(TunnelConfig.DNS_ADDR)
                .addRoute(TunnelConfig.FAKE_NET, TunnelConfig.FAKE_PREFIX)
            builder.addDisallowedApplication(packageName)   // kendi soketlerimiz tünele girmesin
            val pfd = builder.establish() ?: throw IllegalStateException("VPN izni yok")
            tun = pfd

            val cfg = File(filesDir, "tunnel.yml").also { it.writeText(TunnelConfig.render(port)) }
            TProxyService.TProxyStartService(cfg.absolutePath, pfd.fd)
            isRunning = true
            broadcastState()
        } catch (e: Throwable) {
            Log.e("Bypass", "tunnel start failed", e)
            stopTunnel()          // Python çekirdeği de kapansın
            stopSelf(startId)
        }
    }

    private fun stopTunnel() {
        try { if (isRunning) TProxyService.TProxyStopService() } catch (_: Throwable) {}
        try { tun?.close() } catch (_: Throwable) {}
        tun = null
        try { if (Python.isStarted()) Python.getInstance().getModule("bypass_mobile").callAttr("stop") } catch (_: Throwable) {}
        isRunning = false
        broadcastState()
    }

    private fun broadcastState() {
        sendBroadcast(Intent(ACTION_STATE).setPackage(packageName).putExtra("running", isRunning))
    }

    override fun onRevoke() { worker.execute { stopTunnel() }; super.onRevoke() }
    override fun onDestroy() { worker.execute { stopTunnel() }; super.onDestroy() }

    companion object {
        private val worker = Executors.newSingleThreadExecutor()   // servis örnekleri arasında ortak

        @Volatile var isRunning = false
            private set

        const val ACTION_STOP = "com.bypass.app.STOP"
        const val ACTION_STATE = "com.bypass.app.STATE"
    }
}
