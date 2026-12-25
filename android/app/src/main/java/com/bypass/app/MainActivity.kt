package com.bypass.app

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.net.ConnectivityManager
import android.net.VpnService
import android.os.Build
import android.os.Bundle
import android.widget.Button
import android.widget.TextView
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat

class MainActivity : AppCompatActivity() {
    private lateinit var status: TextView

    private val consent = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { r ->
        if (r.resultCode == RESULT_OK) startService(Intent(this, BypassVpnService::class.java))
        else Toast.makeText(this, R.string.vpn_denied, Toast.LENGTH_LONG).show()
    }

    private val receiver = object : BroadcastReceiver() {
        override fun onReceive(c: Context?, i: Intent?) {
            status.setText(if (i?.getBooleanExtra("running", false) == true) R.string.running else R.string.stopped)
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)
        status = findViewById(R.id.status)
        findViewById<Button>(R.id.start).setOnClickListener { start() }
        findViewById<Button>(R.id.stop).setOnClickListener {
            startService(Intent(this, BypassVpnService::class.java).setAction(BypassVpnService.ACTION_STOP))
        }
    }

    override fun onStart() {
        super.onStart()
        ContextCompat.registerReceiver(this, receiver, IntentFilter(BypassVpnService.ACTION_STATE),
            ContextCompat.RECEIVER_NOT_EXPORTED)
        // ekran dönünce / geri gelince mevcut durumu göster
        status.setText(if (BypassVpnService.isRunning) R.string.running else R.string.stopped)
    }

    override fun onStop() {
        unregisterReceiver(receiver)
        super.onStop()
    }

    private fun start() {
        warnIfPrivateDns()
        val prepare = VpnService.prepare(this)
        if (prepare != null) consent.launch(prepare)
        else startService(Intent(this, BypassVpnService::class.java))
    }

    /** Katı "Özel DNS" (DoT) açıksa sistem DNS'i VPN'i atlayabilir; kullanıcıyı uyar. */
    private fun warnIfPrivateDns() {
        if (Build.VERSION.SDK_INT < 28) return
        val cm = getSystemService(ConnectivityManager::class.java) ?: return
        val lp = cm.getLinkProperties(cm.activeNetwork) ?: return
        if (lp.isPrivateDnsActive && !lp.privateDnsServerName.isNullOrEmpty())
            Toast.makeText(this, R.string.private_dns_warning, Toast.LENGTH_LONG).show()
    }
}
