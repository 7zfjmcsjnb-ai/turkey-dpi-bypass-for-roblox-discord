#!/usr/bin/env python3
"""
İSTEĞE BAĞLI / DENEYSEL modül: Discord Sesli Sohbet UDP DPI denemesi.
UYARI:
  1) Python standart kütüphanesi değildir; `pip install pydivert` ve Yönetici izni gerekir.
  2) Gerçek Vodafone hattında DOĞRULANMAMIŞTIR.
  3) Eğer ISS Discord ses IP'lerini/UDP portlarını tamamen düşürüyorsa çalışmaz;
     bu durumda Cloudflare WARP / WireGuard split-tunnel kullanılmalıdır.

Mantık: Discord'un ses portu aralığındaki (50000-65535) ilk giden UDP el sıkışma/IP-Discovery
paketlerinden önce TTL=2 sahte (decoy) bir UDP paketi göndererek pasif UDP DPI'ını şaşırtmayı dener.
"""
import socket
import sys

try:
    import pydivert
except ImportError:
    print("Bu isteğe bağlı modül için 'pydivert' gerekir: pip install pydivert")
    sys.exit(1)


def send_decoy_udp(dst_ip, dst_port, ttl=2):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.setsockopt(socket.IPPROTO_IP, socket.IP_TTL, ttl)
        s.sendto(b"\x00" * 8, (dst_ip, dst_port))
    except Exception:
        pass
    finally:
        s.close()


def main():
    seen = set()
    flt = "outbound and udp and (udp.DstPort >= 50000 or (udp.DstPort >= 19294 and udp.DstPort <= 19344))"
    print("Deneysel Discord UDP ses dinleyicisi çalışıyor (durdurmak için Ctrl+C)...")
    with pydivert.WinDivert(flt) as w:
        for pkt in w:
            key = (pkt.dst_addr, pkt.dst_port)
            if key not in seen:
                seen.add(key)
                send_decoy_udp(pkt.dst_addr, pkt.dst_port, ttl=2)
                print(f"[udp-decoy] {pkt.dst_addr}:{pkt.dst_port}")
            w.send(pkt)


if __name__ == "__main__":
    main()
