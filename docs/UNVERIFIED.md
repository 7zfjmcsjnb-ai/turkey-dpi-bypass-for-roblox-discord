# Doğrulanmayanlar ve varsayımlar / Unverified items and assumptions

Bu liste, bu depodaki kodun **hiçbir gerçek sistemde denenmediği** noktaları ve resmi dokümanla teyit edilmesi gereken
varsayımları içerir. "Çalışıyor" demeden önce her satırı kendi ortamınızda doğrulayın.

## Genel
- Gerçek DPI/DNS zehirlemesi davranışı hiçbir platformda test edilmedi (bu ortamda internet ve ISS yok).
- Refaktör sonrası Windows sürümü Windows'ta ÇALIŞTIRILMADI. Çekirdek testleri ve sahte PowerShell DNS testi Linux'ta geçti;
  `tests.yml` Windows iş akışı henüz çalıştırılmadı.
- `installer.py` ve mevcut README'ler bana verilmedi. Windows kurulum paketi artık `i18n.py` ve `platforms/` klasörünü de
  kopyalamalıdır, aksi halde `bypass.py` içe aktarma hatası verir. Mevcut README'leri yeni README'lerle elle birleştirin.
- Roblox oyun trafiğinin UDP olduğunu hatırlıyorum (resmi dokümanla doğrulanmadı); UDP kapsam dışıdır, bu yüzden Roblox
  web/API/CDN trafiği kapsanır ama oyuna girişin tamamen çalışacağı garanti DEĞİLDİR.

## Windows arayüzü
- `gui.py` gerçek Windows/tkinter/pystray üzerinde çalıştırılmadı; akış sahte kütüphanelerle sınandı.
- `BypassDnsGuard` görevinin PowerShell komutları (`Register-ScheduledTask` vb.) Windows'ta çalıştırılmadı.

## Linux
- systemd-resolved: `/run/systemd/resolved.conf.d/` drop-in (global `DNS=` + `~alan` yönlendirme) ve
  `systemctl reload-or-restart` davranışı gerçek sistemde doğrulanmadı. Global DNS sunucusu olduğu için hedef dışı
  bazı sorgular da yerel sunucuya gelebilir; bunlar DoH ile iletilir.
- `nmcli device modify` geçici değişikliği ve `nmcli device reapply` ile geri dönüş davranışı doğrulanmadı.
- GNOME `gsettings` anahtarları (`org.gnome.system.proxy mode/autoconfig-url`) ve KDE `kioslaverc` (`ProxyType=2`,
  `Proxy Config Script`) değerleri doğrulanmadı.
- systemd birimi artık root olarak, kısıtlı yeteneklerle çalışır; sandbox ayarları gerçek sistemde denenmedi.
- `.deb` üretildi ve içerik listesi kontrol edildi; hiçbir sisteme KURULMADI. AppImage yalnızca zipapp adımına kadar denendi
  (appimagetool burada yok); Python gömülü DEĞİL, hedefte `python3` gerekir.

## macOS
- `/etc/resolver/<alan>` (resolver(5)) kullanımı, macOS sürümleri arasındaki farklar, önbellek temizleme komutları doğrulanmadı.
- `networksetup` çıktı biçimleri ("There aren't any DNS Servers set on ...", `-getautoproxyurl`) hatırlanana göre ayrıştırıldı.
- 127.0.0.1:443 bağlamak için root kullanılıyor; yetki düşürme yok (geri alma için root gerekli).
- py2app/rumps menü çubuğu uygulaması hiç çalıştırılmadı; CI adımı `continue-on-error`.

## Android
- Chaquopy sürümü (16.0.0), AGP/Kotlin sürümleri ve DSL (`chaquopy { defaultConfig { version = ... } }`) doğrulanmadı.
- hev-socks5-tunnel: JNI sınıf/metot adları (`hev.htproxy.TProxyService`, `TProxyStartService(String,int)`, `TProxyStopService()`),
  YAML anahtarları (`tunnel.mtu/ipv4`, `socks5.port/address/udp: 'udp'`), `Android.mk` yapısı ve lisansı (MIT?) doğrulanmadı.
  `HEV_REF` bilerek boş bırakıldı: kaynağı inceleyip bir etiket/commit'e sabitleyin.
- Yalnızca 198.18.0.0/15 rotalandığı için çıkış soketlerinde `VpnService.protect()` gerekmediğini varsayıyorum (doğrulanmadı).
- Ön plan hizmeti (foreground service) eklenmedi; arka planda sistem hizmeti sonlandırabilir.
- Katı "Özel DNS" (DoT), uygulama içi DoH ve sabit IP kullanan uygulamalar yakalanamaz.
- `Os.setsockoptInt` yolu kullanılmıyor: Python çekirdeği `socket.setsockopt(IP_TTL/TCP_NODELAY)` çağırıyor; Android'de IP_TTL'in
  uygulama soketlerinde izinli olduğu doğrulanmadı.

## iOS
- Mac/Xcode/cihaz olmadan yazıldı; derlenmedi, çalıştırılmadı. `project.yml` XcodeGen şeması doğrulanmadı.
- `NEProxySettings.matchDomains` ile alan adı bazlı proxy, paket tünelinin rota olmadan çalışması (sahte tek rota ile),
  uzantı bellek sınırı (~50 MB?) ve uzantı soketlerinin tünel dışında kalması resmi dokümanla doğrulanmalı.
- Sistem proxy'sini yok sayan uygulamalar (birçok oyun/özel ağ yığını) kapsanmaz. Aşama 2 (sahte-IP + tun2socks) yazılmadı.
- Gerekli: ücretli Apple Developer hesabı, Network Extension entitlement'ı (packet-tunnel-provider), App Group, Mac + Xcode.
  App Store kuralları (VPN/NE uygulamaları) ayrıca incelenmeli; dağıtımın TestFlight/ad-hoc olacağı varsayıldı.
