package com.bypass.app

import org.junit.Assert.assertTrue
import org.junit.Test

class TunnelConfigTest {
    @Test fun rendersPortAndLoopbackOnly() {
        val y = TunnelConfig.render(12345)
        assertTrue(y.contains("port: 12345"))
        assertTrue(y.contains("address: 127.0.0.1"))
        assertTrue(y.contains("ipv4: ${TunnelConfig.TUN_ADDR}"))
    }

    @Test fun dnsAddressIsInsideRoutedRange() {
        // 198.18.0.0/15 => 198.18.0.0 - 198.19.255.255
        val p = TunnelConfig.DNS_ADDR.split(".").map { it.toInt() }
        assertTrue(p[0] == 198 && (p[1] == 18 || p[1] == 19))
    }
}
