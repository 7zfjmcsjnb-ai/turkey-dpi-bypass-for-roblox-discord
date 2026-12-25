package com.bypass.app

/** hev-socks5-tunnel YAML yapılandırması (saf Kotlin: birim testlenebilir). Anahtar adları DOĞRULANMADI. */
object TunnelConfig {
    const val TUN_ADDR = "198.18.0.1"
    const val DNS_ADDR = "198.18.0.2"
    const val FAKE_NET = "198.18.0.0"
    const val FAKE_PREFIX = 15
    const val MTU = 1500

    fun render(socksPort: Int): String = """
        tunnel:
          mtu: $MTU
          ipv4: $TUN_ADDR
        socks5:
          port: $socksPort
          address: 127.0.0.1
          udp: 'udp'
    """.trimIndent() + "\n"
}
